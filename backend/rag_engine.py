import os
from dotenv import load_dotenv

from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader, WebBaseLoader, Docx2txtLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

load_dotenv()


class RAGEngine:
    def __init__(self, db_directory="./chroma_db"):
        self.db_directory = db_directory
        
        # Get API keys
        self.openrouter_api_key = os.getenv("OPENROUTER_API_KEY")
        self.grok_api_key = os.getenv("GROK_API_KEY")
        
        # Use OpenRouter for Embeddings (Always)
        self.embeddings = OpenAIEmbeddings(
            model="text-embedding-3-small",
            openai_api_key=self.openrouter_api_key,
            openai_api_base="https://openrouter.ai/api/v1"
        )

        self.prompt = ChatPromptTemplate.from_template(
            """
            Answer the question using ONLY the context below.
            If the answer is not contained in the context, say you don't know.

            Context:
            {context}

            Question:
            {question}
            """
        )

    def _get_vector_store(self, user_id: int, bot_id: int):
        """Get or create a vector store for a specific user and bot"""
        collection_name = f"user_{user_id}_bot_{bot_id}"
        return Chroma(
            collection_name=collection_name,
            persist_directory=self.db_directory,
            embedding_function=self.embeddings
        )

    def _get_llm(self, model_name: str):
        """Returns the appropriate LLM instance based on the model name."""
        if model_name.startswith("grok"):
            if not self.grok_api_key:
                raise ValueError("Grok API Key is missing. Please set GROK_API_KEY in .env")
            
            return ChatOpenAI(
                model=model_name,
                temperature=0.2,
                openai_api_key=self.grok_api_key,
                openai_api_base="https://api.x.ai/v1"
            )
        else:
            # Default to OpenRouter for everything else
            return ChatOpenAI(
                model=model_name,
                temperature=0.2,
                openai_api_key=self.openrouter_api_key,
                openai_api_base="https://openrouter.ai/api/v1"
            )

    def query(self, question: str, user_id: int, bot_id: int, model: str = "google/gemini-2.0-flash-001", system_prompt: str = "You are a helpful assistant.") -> dict:
        try:
            # Get the specific vector store for this user and bot
            vector_store = self._get_vector_store(user_id, bot_id)
            retriever = vector_store.as_retriever(search_kwargs={"k": 4})
            
            # Dynamic Chain Creation with Custom System Prompt
            llm = self._get_llm(model)
            
            prompt = ChatPromptTemplate.from_messages([
                ("system", f"{system_prompt}\n\nContext:\n{{context}}"),
                ("human", "{question}")
            ])
            
            # Retrieve documents first to return them as sources
            docs = retriever.invoke(question)
            if not docs:
                return {
                    "answer": "I couldn't find any relevant information in the provided context.",
                    "sources": []
                }
            
            context = "\n\n".join(doc.page_content for doc in docs)
            
            # Extract unique sources
            sources = list(set([doc.metadata.get("source", "Unknown") for doc in docs]))
            
            chain = prompt | llm | StrOutputParser()
            
            answer = chain.invoke({
                "context": context,
                "question": question
            })
            
            return {
                "answer": answer,
                "sources": sources
            }
        except Exception as e:
            print(f"Error querying RAG: {e}")
            if "429" in str(e) or "ResourceHasBeenExhausted" in str(e):
                return {
                    "answer": "The AI's quota is exhausted. Please try again in 1-2 minutes or use a different API key.",
                    "sources": []
                }
            return {
                "answer": "An error occurred while processing your request.",
                "sources": []
            }

    def ingest_pdf(self, file_path, user_id: int, bot_id: int):
        docs = PyPDFLoader(file_path).load()
        self._process_documents(docs, user_id, bot_id)

    def ingest_docx(self, file_path, user_id: int, bot_id: int):
        loader = Docx2txtLoader(file_path)
        docs = loader.load()
        self._process_documents(docs, user_id, bot_id)

    def ingest_url(self, url, user_id: int, bot_id: int):
        docs = WebBaseLoader(url).load()
        self._process_documents(docs, user_id, bot_id)

    def _process_documents(self, documents, user_id: int, bot_id: int):
        # Check if documents is empty
        if not documents:
            raise Exception("No content found in the document. The file may be empty or unreadable.")
        
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=100
        )

        chunks = splitter.split_documents(documents)
        
        # Check if chunks is empty
        if not chunks or len(chunks) == 0:
            raise Exception("No text could be extracted from the document. Please ensure the PDF contains readable text.")
        
        try:
            vector_store = self._get_vector_store(user_id, bot_id)
            vector_store.add_documents(chunks)
        except Exception as e:
            if "429" in str(e) or "ResourceHasBeenExhausted" in str(e):
                raise Exception("API Quota Exhausted: Could not create embeddings for the document. Please try again in a few minutes.")
            raise e


