# Резервное копирование: pg_dump той же мажорной версии, что и сервер (16), шифрование, загрузка в Object Storage.
FROM postgres:16-alpine
RUN apk add --no-cache aws-cli openssl tzdata bash
ENV TZ=Europe/Moscow
COPY backup.sh restore.sh entrypoint.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/*.sh
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
