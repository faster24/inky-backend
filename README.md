# 🤖 Inky API

Welcome to the Inky API! This is a FastAPI-based web service for one person, running on their own computer. There is no sign-in.

## 🛠️ Quick Setup (3 Easy Steps)

### Step 1: Get the Code
```bash
git clone https://github.com/faster24/inky-backend.git nerd-RAG-backend
cd nerd-RAG-backend
```

### Step 2: Install Dependencies
```bash
# For beginners - use the virtual environment
python3.10 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Step 3: Run the App
```bash
# Simple way
python manage.py

# Or with Docker (recommended)
docker-compose up --build
```

That's it! 🎉 Your API will be running at `http://localhost:8000`

## 📋 Detailed Setup Guide

### Option A: Using Docker (Easiest for Beginners)

Docker is like a "magic box" that contains everything your app needs.

1. **Install Docker** from https://docker.com

2. **Create your `.env` file**:
   - `cp .env.example .env`
   - Set `MONGODB_URI`
   - Set `LLM_MODE=api` with its models, or add an API key in Settings later: the AI CLIs aren't in the Docker image

3. **Run with Docker**:
   ```bash
   docker-compose up --build
   ```

4. **Check if it's working**:
   - Open `http://localhost:8000` in your browser
   - You should see: `{"name":"Inky","version":"1.0.0","status":"running"}`

### Option B: Manual Setup (For Learning)

If you want to understand how everything works:

1. **Install Python 3.10** (if you don't have it)

2. **Create a virtual environment** (like a clean room for your project):
   ```bash
   python3.10 -m venv venv
   source venv/bin/activate  # Linux/Mac
   # OR on Windows: venv\Scripts\activate
   ```

3. **Install the required packages**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Create your `.env` file**: `cp .env.example .env`, then set `MONGODB_URI`

5. **Run the app**:
   ```bash
   python manage.py
   ```

## 🔐 One person, no sign-in

Whoever can reach this server can read everything in it, connected mail included. So it only answers the computer it runs on:

- It listens on `127.0.0.1`. There is no setting to change that. **Don't put it online**, or forward its port to another computer.
- It refuses requests that use another host name, and requests from other websites. If you open the frontend at an unusual address, add it to `ALLOWED_ORIGINS_STR`.
- The Obsidian plugin has its own key for its own folder.

A new database gets one account by itself. If yours has several, from a version that had sign-in, Inky asks once which one to open. The others stay as they are.

## 🤖 The AI

Pick one in **Settings → AI**. Until you do, Inky uses the API key saved in Settings, then `LLM_MODE=api` if it's set, then the first CLI it finds, in this order:

| CLI | Sign in with |
|---|---|
| Claude Code | `claude auth login` |
| Codex | `codex login` |
| Gemini CLI | `gemini`, then follow its steps |

- The one you pick is the only one that gets your text. If it can't answer, Inky says why and doesn't try another.
- Each CLI uses its own default model. Personal settings such as `AGENTS.md`, `GEMINI.md`, MCP servers and Codex's `config.toml` are left out on purpose.
- Codex's sign-in has to be in `~/.codex/auth.json`, which is its default. One kept in the system keychain isn't found.

Documents and mail can contain text written to trick an AI, so the CLIs run without tools. After upgrading one, check that this still holds:

```bash
python scripts/cli_lockdown.py       # what each CLI offers a model. Free, needs no sign-in
python scripts/injection_canary.py   # real attacks with real answers. 7 AI requests per CLI
```

### Example `.env`
```bash
# App settings
APP_NAME=Inky
DEBUG=True

# Server
PORT=8000

# Where you open the frontend
ALLOWED_ORIGINS_STR=http://localhost:5173

# Redis (Caching)
REDIS_HOST=localhost
REDIS_PORT=6379

# MongoDB (Atlas, or local via the mongodb/mongodb-atlas-local Docker image)
MONGODB_URI=mongodb+srv://<username>:<password>@cluster.mongodb.net/
MONGODB_DB_NAME=rag_dashboard
MONGODB_COLLECTION_NAME=documents
MONGODB_VECTOR_INDEX_NAME=vector_index

# AI: no key needed with a CLI. See "The AI" above
```

## 🧪 Testing Your API

### Using the Web Interface (Easiest)
1. Open `http://localhost:8000/docs` in your browser
2. You'll see all available API endpoints with Swagger UI
3. Click on any endpoint to test it
4. Click "Try it out" and fill in the data

### Using Command Line
```bash
# Test if API is running
curl http://localhost:8000/

# Your profile
curl http://localhost:8000/api/v1/auth/me

# Which AI answers, and what else could
curl http://localhost:8000/api/v1/ai
```

## 📚 Learning Resources

- **FastAPI Docs**: https://fastapi.tiangolo.com/
- **Python Virtual Environments**: https://docs.python.org/3/tutorial/venv.html
- **Docker Basics**: https://docker.com/get-started
- **Pydantic v2**: https://docs.pydantic.dev/latest/
- **LangChain**: https://python.langchain.com/
- **MongoDB Atlas Vector Search**: https://www.mongodb.com/products/platform/atlas-vector-search

## 🤝 Contributing

1. Create a new branch for your changes
2. Make your changes
3. Test everything works
4. Create a pull request

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

---

**Need help?** Check the `/docs` endpoint for interactive API documentation!
