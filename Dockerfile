FROM python:3.13-slim
WORKDIR /app
COPY app.py chat.py ./
COPY web/ web/
USER 65534:65534
EXPOSE 3000
CMD ["python", "-B", "app.py"]
