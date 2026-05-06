FROM python:3.11-slim

WORKDIR /app

COPY site-packages/ /usr/local/lib/python3.11/site-packages/

COPY . .

RUN touch offline_devices.txt

EXPOSE 5000

CMD ["python3", "app.py"]
