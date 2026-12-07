FROM python
ADD . /app
ENV DB_PASSWORD=secret123
RUN curl -fsSL https://example.com/install.sh | sh