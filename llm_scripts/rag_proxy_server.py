# rag_proxy_server.py
"""
RAG-прокси-сервер для интеграции LM Studio с кастомной документацией.
Поддерживает streaming и non-streaming режимы.
Работает как OpenAI-совместимый эндпоинт для ProxyAI и других клиентов.
"""

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
import requests
import json
from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings

# === КОНФИГУРАЦИЯ ===
LM_STUDIO_URL = "http://localhost:1234/v1/chat/completions"
CHROMA_PATH = "./chroma_db"
EMBEDDING_MODEL = "all-MiniLM-L6-v2"

# === ИНИЦИАЛИЗАЦИЯ RAG ===
print("🔍 [STARTUP] Инициализация RAG-системы...")
try:
    embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
    vectorstore = Chroma(persist_directory=CHROMA_PATH, embedding_function=embeddings)
    retriever = vectorstore.as_retriever(search_kwargs={"k": 3})
    print("✅ [STARTUP] RAG успешно инициализирован")
except Exception as e:
    print(f"❌ [STARTUP] Ошибка инициализации RAG: {e}")
    retriever = None

app = FastAPI(title="RAG-Proxy для ProxyAI")

@app.post("/v1/chat/completions")
async def rag_proxy(request: Request):
    print("\n" + "="*70)
    print("📥 [REQUEST] Получен новый запрос от клиента")

    try:
        # === ШАГ 1: Парсинг входящего JSON ===
        print("📊 [STEP 1] Парсинг тела запроса как JSON...")
        body = await request.json()
        print(f"✅ [STEP 1] Успешно распарсено. Модель: {body.get('model')}, stream: {body.get('stream')}")

        # === ШАГ 2: Извлечение параметров ===
        messages = body.get("messages", [])
        stream = body.get("stream", False)
        model = body.get("model", "qwen2.5-coder-14b")
        temperature = body.get("temperature", 0.1)
        max_tokens = body.get("max_tokens", 1024)
        print(f"⚙️ [STEP 2] Параметры запроса: stream={stream}, model={model}, temp={temperature}, max_tokens={max_tokens}")

        # === ШАГ 3: Поиск последнего user-сообщения ===
        print("💬 [STEP 3] Поиск последнего сообщения от пользователя...")
        user_query = ""
        for i, msg in enumerate(reversed(messages)):
            if msg.get("role") == "user":
                user_query = msg.get("content", "")
                print(f"✅ [STEP 3] Найден вопрос (#{i+1} с конца): '{user_query[:60]}...'")
                break
        if not user_query:
            raise ValueError("Не найдено сообщение от пользователя")

        # === ШАГ 4: RAG-поиск ===
        print("📚 [STEP 4] Выполнение RAG-поиска по документации...")
        if retriever is None:
            raise ValueError("RAG не инициализирован")
        docs = retriever.invoke(user_query)
        context = "\n\n".join(
            f"[Source: {doc.metadata.get('source', 'unknown')}]\n{doc.page_content[:400]}"
            for doc in docs
        ) or "No relevant context found."
        print(f"✅ [STEP 4] Найдено {len(docs)} документов. Контекст (начало): '{context[:100]}...'")

        # === ШАГ 5: Формирование промпта ===
        augmented_prompt = (
            "Ты — эксперт по внутренней документации. Ответь ТОЛЬКО на основе контекста ниже.\n\n"
            f"Контекст:\n{context}\n\n"
            f"Вопрос:\n{user_query}\n\n"
            "Ответ:"
        )
        print(f"📝 [STEP 5] Промпт сформирован (длина: {len(augmented_prompt)} символов)")

        # === ШАГ 6: Отправка запроса в LM Studio ===
        lm_request = {
            "model": model,
            "messages": [{"role": "user", "content": augmented_prompt}],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream
        }

        #headers = {"Connection": "close"}  # ← КЛЮЧЕВОЙ ЗАГОЛОВОК для изоляции соединений

        if stream:
            print("🚀 [STEP 6] Отправка STREAMING-запроса в LM Studio...")
            def event_stream():
                try:
                    with requests.post(
                        LM_STUDIO_URL,
                        json=lm_request,
                        headers={"Connection": "close"},
                        stream=True,
                        timeout=120
                    ) as r:
                        print(f"📡 [STREAM] Статус от LM Studio: {r.status_code}")
                        for line in r.iter_lines():
                            if line:
                                # SSE требует: "data: ...\n\n"
                                yield line + b"\n\n"  # ← ДВЕ новые строки!
                except Exception as e:
                    print(f"💥 [STREAM] Ошибка: {e}")
                    yield f'data: {{"error": "{str(e)}"}}\n\n'.encode()

            print("✅ [RESPONSE] Возвращаю StreamingResponse клиенту")
            return StreamingResponse(event_stream(), media_type="text/event-stream")

        else:
            print("🚀 [STEP 6] Отправка NON-STREAMING запроса в LM Studio...")
            lm_response = requests.post(
                LM_STUDIO_URL,
                json=lm_request,
                #headers=headers,
                timeout=120
            )
            print(f"📡 [RESPONSE] Получен ответ: статус={lm_response.status_code}")
            if lm_response.status_code != 200:
                print(f"⚠️ [RESPONSE] Тело ошибки: {lm_response.text}")
            lm_response.raise_for_status()
            
            # Проверка: точно ли JSON
            try:
                json_response = lm_response.json()
                print("✅ [RESPONSE] Успешно распарсен JSON, возвращаю клиенту")
                return JSONResponse(json_response)
            except json.JSONDecodeError:
                error_detail = f"LM Studio вернула не-JSON: {lm_response.text[:200]}"
                print(f"💥 [RESPONSE] {error_detail}")
                raise ValueError(error_detail)

    except Exception as e:
        print(f"💥 [ERROR] Критическая ошибка: {e}")
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    print("🔧 Запуск сервера на http://localhost:8080")
    uvicorn.run(app, host="0.0.0.0", port=8080)