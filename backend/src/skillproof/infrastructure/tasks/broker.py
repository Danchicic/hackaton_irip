from taskiq import AsyncBroker
from taskiq_redis import ListQueueBroker

from skillproof.config import get_settings


def create_broker(redis_url: str) -> AsyncBroker:
    # BRPOP blocks until a task arrives: redis-py 8 defaults to a 5 s socket timeout, which kills the listener.
    return ListQueueBroker(url=redis_url, queue_name="skillproof", socket_timeout=None, health_check_interval=30)


broker = create_broker(get_settings().redis_url)
