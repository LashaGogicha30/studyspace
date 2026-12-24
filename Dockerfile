FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0
COPY studyspace ./studyspace
RUN useradd --create-home app && mkdir /data && chown app /data
USER app
ENV STUDYSPACE_DATA=/data
VOLUME /data
EXPOSE 8000
# ბაზა მხოლოდ პირველ გაშვებაზე იქმნება, შემდეგ მონაცემები volume-ში რჩება
CMD ["sh", "-c", "flask --app studyspace init-db --if-missing && exec gunicorn --workers 2 --bind 0.0.0.0:8000 --preload 'studyspace:create_app()'"]
