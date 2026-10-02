su app -s /bin/sh -c 'cd /opt/money-allocation/src; git pull --ff-only; git log --oneline -1' && \
su app -s /bin/sh -c 'cd /opt/money-allocation/src; uv sync --frozen --python-preference only-system --no-install-package mysqlclient'  && \
su app -s /bin/sh -c 'cd /opt/money-allocation/src; uv pip install --no-deps /opt/wheels/mysqlclient-2.3.0-cp312-cp312-linux_x86_64.whl' && \
su app -s /bin/sh -c 'cd /opt/money-allocation/src; set -a; . /etc/money-allocation.env; set +a; .venv/bin/python manage.py migrate' && \
su app -s /bin/sh -c 'cd /opt/money-allocation/src; set -a; . /etc/money-allocation.env; set +a; .venv/bin/python manage.py collectstatic --noinput' && \
rc-service money-allocation restart && rc-service money-allocation status