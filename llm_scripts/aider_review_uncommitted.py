#!/usr/bin/env python3
"""
AI Code Review для НЕЗАКОММИЧЕННЫХ изменений.
Запускать вручную из терминала (например, Android Studio).
"""

import subprocess
import sys
import os
from datetime import datetime

# Перед любыми вызовами git:
os.environ["GIT_CONFIG_PARAMETERS"] = "'core.quotepath=false' 'core.precomposeUnicode=false'"
os.environ["PYTHONIOENCODING"] = "utf-8"

def log(msg):
    """Печатает сообщение с временной меткой до секунд."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {msg}")

# === НАСТРОЙКИ ===
MODEL = "openai/qwen2.5-coder-14b"  # ← ЗАМЕНИТЕ НА СВОЮ МОДЕЛЬ!
#LM_STUDIO_API_URL = "http://localhost:1234/v1"
LM_STUDIO_API_URL = "http://192.168.0.94:1234/v1"
# =================

PROMPT = """
Проанализируй НЕЗАКОММИЧЕННЫЕ изменения в репозитории (git diff).
Найди баги, уязвимости, стилевые ошибки, проблемы с читаемостью и производительностью.
Предложи конкретные улучшения.
Ответь на русском языке в формате Markdown:
## Общие замечания
## Потенциальные баги
## Проблемы с безопасностью
## Стилистические нарушения
## Возможности для оптимизации
## Улучшения читаемости
"""

def get_uncommitted_diff():
    """Получает diff незакоммиченных изменений (git diff без аргументов)."""
    log("Получение незакоммиченных изменений (git diff)...")
    try:
        diff = subprocess.check_output(
            ["git", "diff"],
            text=True,
            encoding='utf-8',
            stderr=subprocess.STDOUT
        )
        if not diff.strip():
            log("Нет незакоммиченных изменений для анализа.")
            return None
        log(f"Получено {len(diff)} символов изменений.")
        return diff
    except subprocess.CalledProcessError as e:
        log(f"Ошибка при выполнении git diff: {e.output}")
        sys.exit(1)
    except FileNotFoundError:
        log("Git не найден. Убедитесь, что вы в репозитории.")
        sys.exit(1)

def run_aider(prompt):
    """Запускает aider с промптом."""
    log("Запуск Aider для анализа...")
    cmd = [
        "aider",
        "--model", MODEL,
        "--message", prompt,
        "--no-auto-commits",
        "--dry-run",
        "--openai-api-base", LM_STUDIO_API_URL,
        "--openai-api-key", "sk-xxx",
        "--yes-always",
        "--no-git",
        "--no-show-model-warnings",
    ]
    try:
        log(f"Выполнение команды: {' '.join(cmd[:3])} ...")
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=600
        )
        if result.returncode != 0:
            log(f"Ошибка Aider (stderr):\n{result.stderr}")
            sys.exit(1)
        log("Aider завершил работу успешно.")
        return result.stdout
    except subprocess.TimeoutExpired:
        log("Aider не ответил за 600 секунд (10 минут).")
        sys.exit(1)

def clean_output(raw):
    """Очищает вывод Aider от служебных строк."""
    skip_patterns = [
        "Aider:", "Using model", "Running on", "Added", "Removed", "From", "To",
        "Saving", "No changes", "Error", "user:", "assistant:", ">>>", "Saved",
        "Created", "System info:", "Model:", "Git repo:", "Repo-map:", "Aider v",
        "litellm.", "Warning", "https://", "Can't initialize", "Terminal does",
        "AuthenticationError", "api_key", "LLM Provider NOT provided"
    ]
    lines = []
    for line in raw.splitlines():
        if not any(skip in line for skip in skip_patterns):
            lines.append(line)
    return "\n".join(lines).strip()

def save_report(content):
    """Сохраняет отчёт в файл с временной меткой."""
    if not content.strip():
        log("Пустой ответ от AI — отчёт не сохранён.")
        return
    filename = f"commit_reports/ai_review_uncommitted.md"
    with open(filename, "w", encoding="utf-8") as f:
        f.write(content)
    log(f"Отчёт сохранён в файл: {filename}")

def main():
    log("=== Начало AI-ревью незакоммиченных изменений ===")
    
    diff = get_uncommitted_diff()
    if diff is None:
        log("=== Ревью не требуется (нет изменений) ===")
        return

    full_prompt = PROMPT + f"\n\n---\nGit diff (незакоммиченные изменения):\n```\n{diff}\n```"
    
    raw_output = run_aider(full_prompt)
    clean_response = clean_output(raw_output)
    
    save_report(clean_response)
    log("=== Ревью завершено ===")

if __name__ == "__main__":
    main()