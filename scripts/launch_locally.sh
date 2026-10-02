set -a; . ./.env; set +a && \
docker compose up -d && \
uv sync && \
uv run python manage.py migrate && uv run python manage.py runserver