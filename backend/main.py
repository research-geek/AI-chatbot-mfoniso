from fastapi import FastAPI, UploadFile, File, Form, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm, HTTPAuthorizationCredentials, HTTPBearer
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from rag_engine import RAGEngine
from database import init_db, get_db, User, Bot
from auth import (
    get_current_user,
    get_current_user_optional,
    create_access_token,
    get_password_hash,
    verify_password,
    ACCESS_TOKEN_EXPIRE_MINUTES
)
from pydantic import BaseModel, EmailStr
from typing import List, Optional
import uvicorn
import os
import shutil

app = FastAPI(title="Custom AI Chatbot API")

# Mount static files for widget
app.mount("/static", StaticFiles(directory="static"), name="static")

# Enable CORS for frontend integration
origins = ["*"] # Define origins for CORS
# Debug: Print allowed origins
print(f"Allowed Origins: {origins}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize database
init_db()

# Initialize RAG Engine
rag = RAGEngine()

# Pydantic models for request/response
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str

class LoginRequest(BaseModel):
    email: str
    password: str

class CreateBotRequest(BaseModel):
    name: str

class UpdateBotRequest(BaseModel):
    name: Optional[str] = None
    system_prompt: Optional[str] = None
    is_public: Optional[bool] = None

@app.get("/")
def read_root():
    return {"status": "ok", "message": "Chatbot API is running"}

# Authentication endpoints
@app.post("/register")
def register(request: RegisterRequest, db: Session = Depends(get_db)):
    try:
        print(f"Registration attempt for email: {request.email}")
        
        # Validate input
        if not request.email or not request.password:
            raise HTTPException(status_code=400, detail="Email and password are required")
        
        if len(request.password) < 6:
            raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
        
        # Check if user already exists
        existing_user = db.query(User).filter(User.email == request.email).first()
        if existing_user:
            raise HTTPException(status_code=400, detail="Email already registered")
        
        # Create new user
        new_user = User(
            email=request.email,
            password_hash=get_password_hash(request.password)
        )
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
        
        # Create access token
        access_token = create_access_token(data={"sub": str(new_user.id)})
        
        print(f"User registered successfully: {new_user.email}")
        
        return {
            "access_token": access_token,
            "token_type": "bearer",
            "user_id": new_user.id,
            "email": new_user.email
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error during registration: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Registration failed: {str(e)}")

@app.post("/login")
def login(request: LoginRequest, db: Session = Depends(get_db)):
    # Find user
    user = db.query(User).filter(User.email == request.email).first()
    if not user or not verify_password(request.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password"
        )
    
    # Create access token
    access_token = create_access_token(data={"sub": str(user.id)})
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user_id": user.id,
        "email": user.email
    }

# Bot management endpoints
@app.get("/bots")
def list_bots(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bots = db.query(Bot).filter(Bot.user_id == current_user.id).all()
    return {
        "bots": [{"id": bot.id, "name": bot.name, "created_at": bot.created_at} for bot in bots]
    }

@app.post("/bots/create")
def create_bot(request: CreateBotRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    new_bot = Bot(
        user_id=current_user.id,
        name=request.name
    )
    db.add(new_bot)
    db.commit()
    db.refresh(new_bot)
    return {"id": new_bot.id, "name": new_bot.name, "message": "Bot created successfully"}

@app.put("/bots/{bot_id}")
def update_bot(
    bot_id: int,
    request: UpdateBotRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    bot = db.query(Bot).filter(Bot.id == bot_id, Bot.user_id == current_user.id).first()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found")

    if request.name:
        bot.name = request.name
    if request.system_prompt:
        bot.system_prompt = request.system_prompt
    if request.is_public is not None:
        bot.is_public = request.is_public

    db.commit()
    db.refresh(bot) # Refresh bot to get updated values
    return {
        "message": "Bot updated successfully", 
        "id": bot.id, 
        "name": bot.name, 
        "system_prompt": bot.system_prompt, 
        "is_public": bot.is_public,
        "created_at": bot.created_at
    }

# Protected chatbot endpoints
@app.post("/chat")
async def chat(
    question: str = Form(...), 
    bot_id: int = Form(...),
    model: str = Form("google/gemini-2.0-flash-001"),
    current_user: Optional[User] = Depends(get_current_user_optional),
    db: Session = Depends(get_db)
):
    try:
        # Check if bot exists
        bot = db.query(Bot).filter(Bot.id == bot_id).first()
        if not bot:
            raise HTTPException(status_code=404, detail="Bot not found")
        
        # Access Control Logic
        if current_user:
            # If logged in, check ownership (or potentially allow if public too)
            if bot.user_id != current_user.id and not bot.is_public:
                raise HTTPException(status_code=403, detail="Access denied")
            # If they own it, or it's public, they can chat.
            user_id_for_rag = current_user.id
        else:
            # If not logged in, bot MUST be public
            if not bot.is_public:
                raise HTTPException(status_code=401, detail="Authentication required for this bot")
            # For public anonymous access, we need a way to reference the owner's vector store.
            # The RAGEngine uses (user_id, bot_id) to locate the chroma collection.
            # So we use the bot's owner_id.
            user_id_for_rag = bot.user_id

        response = rag.query(
            question, 
            user_id=user_id_for_rag, 
            bot_id=bot_id, 
            model=model,
            system_prompt=bot.system_prompt
        )
        
        return {
            "question": question, 
            "answer": response["answer"], 
            "sources": response["sources"],
            "model": model,
            "bot_name": bot.name
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error in chat endpoint: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/ingest/pdf")
async def ingest_pdf(
    file: UploadFile = File(...),
    bot_id: int = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Verify bot ownership
    bot = db.query(Bot).filter(Bot.id == bot_id, Bot.user_id == current_user.id).first()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found or access denied")
    
    temp_path = f"temp_{file.filename}"
    try:
        # Save uploaded file
        with open(temp_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Ingest the PDF
        rag.ingest_pdf(temp_path, user_id=current_user.id, bot_id=bot_id)
        return {"status": "success", "message": f"Ingested {file.filename} into bot {bot.name}"}
    except Exception as e:
        print(f"ERROR IN PDF INGESTION: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)

@app.post("/ingest/docx")
async def ingest_docx(
    bot_id: int = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Verify bot ownership
    bot = db.query(Bot).filter(Bot.id == bot_id, Bot.user_id == current_user.id).first()
    if not bot:
        raise HTTPException(status_code=403, detail="Bot not found or access denied")

    temp_path = f"temp_{file.filename}"
    try:
        # Save uploaded file
        with open(temp_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Ingest the DOCX
        rag.ingest_docx(temp_path, user_id=current_user.id, bot_id=bot_id)
        return {"status": "success", "message": f"Ingested {file.filename} into bot {bot.name}"}
    except Exception as e:
        print(f"Error ingesting DOCX: {e}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)

@app.post("/ingest/url")
async def ingest_url(
    url: str = Form(...),
    bot_id: int = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    # Verify bot ownership
    bot = db.query(Bot).filter(Bot.id == bot_id, Bot.user_id == current_user.id).first()
    if not bot:
        raise HTTPException(status_code=404, detail="Bot not found or access denied")
    
    try:
        rag.ingest_url(url, user_id=current_user.id, bot_id=bot_id)
        return {"status": "success", "message": f"Ingested URL: {url} into bot {bot.name}"}
    except Exception as e:
        print(f"ERROR IN URL INGESTION: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
