FROM docker.io/library/python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 STUDIO_DATA=/data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY dialogue.py employment.py awareness.py movement.py catalog.py lore.py commissions.py sky.py waking.py accounts.py routing.py quests.py quest_links.py server.py store.py domain.py engine.py scenery.py roads.py community.py goods.py estate.py sleep.py life.py activity.py trial.py experience.py ./
COPY web ./web
USER 1000:1000
CMD ["sh","-c","umask 077; exec uvicorn server:app --no-access-log --host ${STUDIO_HOST:-127.0.0.1} --port ${STUDIO_PORT:-8780}"]
