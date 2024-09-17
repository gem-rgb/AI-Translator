"""Redis connection and Pub/Sub manager with local fallback."""

import asyncio
import json
import logging
from typing import Any, AsyncGenerator

try:
    import redis.asyncio as redis
except ImportError:
    redis = None

from config import config

logger = logging.getLogger(__name__)


class RedisManager:
    """Manages Redis connection and Pub/Sub, with an in-memory fallback."""

    def __init__(self):
        self._redis_client = None
        self._local_queues: dict[str, list[asyncio.Queue]] = {}
        self._enabled = False
        self._redis_url = config.get("redis_url", "redis://localhost:6379/0")
    
    async def connect(self) -> bool:
        """Attempt to connect to Redis. Returns True if successful."""
        if redis is None:
            logger.info("Redis library not installed, using local fallback.")
            self._enabled = False
            return False

        try:
            self._redis_client = redis.from_url(self._redis_url, decode_responses=True)
            await self._redis_client.ping()
            self._enabled = True
            logger.info("Successfully connected to Redis at %s", self._redis_url)
            return True
        except Exception as exc:
            logger.warning("Failed to connect to Redis, using local fallback: %s", exc)
            self._enabled = False
            self._redis_client = None
            return False

    async def get(self, key: str) -> str | None:
        """Get a value by key."""
        if self._enabled and self._redis_client:
            try:
                return await self._redis_client.get(key)
            except Exception as exc:
                logger.error("Redis get failed: %s", exc)
        return None

    async def set(self, key: str, value: str) -> bool:
        """Set a value by key."""
        if self._enabled and self._redis_client:
            try:
                await self._redis_client.set(key, value)
                return True
            except Exception as exc:
                logger.error("Redis set failed: %s", exc)
        return False

    async def publish(self, channel: str, message: dict[str, Any]) -> None:
        """Publish a message to a channel."""
        payload = json.dumps(message, ensure_ascii=False)
        
        if self._enabled and self._redis_client:
            try:
                await self._redis_client.publish(channel, payload)
                return
            except Exception as exc:
                logger.error("Redis publish failed: %s", exc)
                # Fallback to local if Redis fails dynamically
        
        # Local fallback publish
        if channel in self._local_queues:
            for q in list(self._local_queues[channel]):
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    q.put_nowait(payload)
                except asyncio.QueueFull:
                    pass

    async def subscribe(self, channel: str) -> AsyncGenerator[dict[str, Any], None]:
        """Subscribe to a channel and yield messages."""
        if self._enabled and self._redis_client:
            try:
                pubsub = self._redis_client.pubsub()
                await pubsub.subscribe(channel)
                async for message in pubsub.listen():
                    if message["type"] == "message":
                        try:
                            yield json.loads(message["data"])
                        except json.JSONDecodeError:
                            yield {"text": message["data"]}
                return
            except Exception as exc:
                logger.error("Redis subscribe failed: %s", exc)
                
        # Local fallback subscribe
        queue = asyncio.Queue(maxsize=100)
        if channel not in self._local_queues:
            self._local_queues[channel] = []
        self._local_queues[channel].append(queue)
        
        try:
            while True:
                payload_str = await queue.get()
                try:
                    yield json.loads(payload_str)
                except json.JSONDecodeError:
                    yield {"text": payload_str}
        finally:
            if channel in self._local_queues:
                if queue in self._local_queues[channel]:
                    self._local_queues[channel].remove(queue)
                if not self._local_queues[channel]:
                    del self._local_queues[channel]

redis_manager = RedisManager()
