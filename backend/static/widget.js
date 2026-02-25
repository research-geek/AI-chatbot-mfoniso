(function () {
    // Get the script element to read configuration
    const scriptTag = document.currentScript || document.querySelector('script[data-bot-id]');
    const botId = scriptTag.getAttribute('data-bot-id');
    const apiUrl = scriptTag.getAttribute('data-api-url') || 'http://localhost:8000'; // Default to localhost if not set

    if (!botId) {
        console.error('Chatbot Widget: data-bot-id attribute is missing.');
        return;
    }

    // Inject CSS
    const style = document.createElement('style');
    style.textContent = `
        .chatbot-widget-launcher {
            position: fixed;
            bottom: 20px;
            right: 20px;
            width: 60px;
            height: 60px;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            border-radius: 50%;
            cursor: pointer;
            box-shadow: 0 4px 12px rgba(0,0,0,0.15);
            display: flex;
            align-items: center;
            justify-content: center;
            z-index: 9999;
            transition: transform 0.3s;
        }
        .chatbot-widget-launcher:hover {
            transform: scale(1.1);
        }
        .chatbot-widget-launcher svg {
            width: 30px;
            height: 30px;
            fill: white;
        }
        .chatbot-widget-container {
            position: fixed;
            bottom: 90px;
            right: 20px;
            width: 350px;
            height: 500px;
            background: white;
            border-radius: 12px;
            box-shadow: 0 5px 20px rgba(0,0,0,0.2);
            z-index: 9999;
            display: none;
            flex-direction: column;
            overflow: hidden;
            font-family: 'Segoe UI', sans-serif;
            opacity: 0;
            transform: translateY(20px);
            transition: opacity 0.3s, transform 0.3s;
        }
        .chatbot-widget-container.open {
            display: flex;
            opacity: 1;
            transform: translateY(0);
        }
        .chatbot-header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 15px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .chatbot-header h3 {
            margin: 0;
            font-size: 16px;
        }
        .chatbot-close {
            cursor: pointer;
            font-size: 20px;
        }
        .chatbot-messages {
            flex: 1;
            padding: 15px;
            overflow-y: auto;
            background: #f8f9fa;
        }
        .chatbot-message {
            margin-bottom: 10px;
            padding: 8px 12px;
            border-radius: 8px;
            max-width: 80%;
            font-size: 14px;
            line-height: 1.4;
        }
        .chatbot-message.user {
            background: #667eea;
            color: white;
            margin-left: auto;
        }
        .chatbot-message.bot {
            background: #e9ecef;
            color: #333;
        }
        .chatbot-input-area {
            padding: 10px;
            border-top: 1px solid #eee;
            display: flex;
            gap: 10px;
        }
        .chatbot-input {
            flex: 1;
            padding: 8px;
            border: 1px solid #ddd;
            border-radius: 4px;
            outline: none;
        }
        .chatbot-input:focus {
            border-color: #667eea;
        }
        .chatbot-send {
            background: #667eea;
            color: white;
            border: none;
            padding: 8px 15px;
            border-radius: 4px;
            cursor: pointer;
        }
        .chatbot-sources {
            font-size: 11px;
            color: #666;
            margin-top: 5px;
            border-top: 1px solid #ccc;
            padding-top: 5px;
        }
    `;
    document.head.appendChild(style);

    // Create Launcher
    const launcher = document.createElement('div');
    launcher.className = 'chatbot-widget-launcher';
    launcher.innerHTML = `
        <svg viewBox="0 0 24 24">
            <path d="M20 2H4c-1.1 0-2 .9-2 2v18l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2z"/>
        </svg>
    `;
    document.body.appendChild(launcher);

    // Create container
    const container = document.createElement('div');
    container.className = 'chatbot-widget-container';
    container.innerHTML = `
        <div class="chatbot-header">
            <h3>Chat Assistant</h3>
            <div class="chatbot-close">&times;</div>
        </div>
        <div class="chatbot-messages" id="chatbot-messages"></div>
        <div class="chatbot-input-area">
            <input type="text" class="chatbot-input" placeholder="Ask a question..." />
            <button class="chatbot-send">Send</button>
        </div>
    `;
    document.body.appendChild(container);

    // Elements
    const messagesDiv = container.querySelector('#chatbot-messages');
    const input = container.querySelector('.chatbot-input');
    const sendBtn = container.querySelector('.chatbot-send');
    const closeBtn = container.querySelector('.chatbot-close');

    // Toggle logic
    let isOpen = false;
    function toggleChat() {
        isOpen = !isOpen;
        if (isOpen) {
            container.classList.add('open');
            input.focus();
        } else {
            container.classList.remove('open');
        }
    }

    launcher.addEventListener('click', toggleChat);
    closeBtn.addEventListener('click', toggleChat);

    // Message logic
    function addMessage(text, type, sources = []) {
        const div = document.createElement('div');
        div.className = `chatbot-message ${type}`;

        let content = text;
        if (type === 'bot' && sources && sources.length > 0) {
            content += `<div class="chatbot-sources"><strong>Sources:</strong> ${sources.join(', ')}</div>`;
        }

        div.innerHTML = content;
        messagesDiv.appendChild(div);
        messagesDiv.scrollTop = messagesDiv.scrollHeight;
    }

    async function sendMessage() {
        const text = input.value.trim();
        if (!text) return;

        addMessage(text, 'user');
        input.value = '';

        const formData = new FormData();
        formData.append('question', text);
        formData.append('bot_id', botId);
        // We don't send Authorization header here. Backend must handle public access.

        try {
            const response = await fetch(`${apiUrl}/chat`, {
                method: 'POST',
                body: formData
            });

            const data = await response.json();
            if (response.ok) {
                addMessage(data.answer, 'bot', data.sources);
            } else {
                addMessage(data.detail || "Error: Ensure this bot is set to Public.", 'bot');
            }
        } catch (e) {
            addMessage("Connection error.", 'bot');
        }
    }

    sendBtn.addEventListener('click', sendMessage);
    input.addEventListener('keypress', (e) => {
        if (e.key === 'Enter') sendMessage();
    });

})();
