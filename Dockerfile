FROM python:3.14-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip check
COPY bot.py words.json ./
COPY services/ services/
COPY keyboards/ keyboards/
CMD ["python", "-u", "bot.py"]
