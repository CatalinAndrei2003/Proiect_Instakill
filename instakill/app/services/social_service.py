
"""Typed application operations; no HTTP or SQL code belongs here."""

from app.domain.models import User, Post
from app.repositories.social_repository import SocialRepository
from app.moderation.base import SpamFilter


class SocialService:
    def __init__(
        self,
        repository: SocialRepository | None = None,
        spam_filter: SpamFilter | None = None,
    ):
        self.repo = repository or SocialRepository()
        self.spam_filter = spam_filter

    def list_users(self) -> list[User]:
        return self.repo.users()

    def get_user(self, user_id: int) -> User | None:
        return self.repo.get_user(user_id)

    def register_user(self, username: str) -> User:
        return self.repo.create_user(username.strip())

    def rename_user(self, user_id: int, username: str) -> User | None:
        return self.repo.update_user(user_id, username.strip())

    def remove_user(self, user_id: int) -> bool:
        return bool(self.repo.delete_user(user_id))

    def list_posts(self) -> list[Post]:
        return self.repo.posts()

    def get_post(self, post_id: int) -> Post | None:
        return self.repo.get_post(post_id)

    def _check_spam(self, content: str) -> str:
        if self.spam_filter is None:
            return "unchecked"

        try:
            result = self.spam_filter.check(content)

            if result.verdict in {"ok", "spam"}:
                return result.verdict

        except Exception:
            pass

        return "unchecked"

    def publish_post(self, user_id: int, content: str) -> Post:
        if not self.repo.get_user(user_id):
            raise LookupError("user not found")

        clean_content = content.strip()
        spam_status = self._check_spam(clean_content)

        return self.repo.create_post(
            user_id,
            clean_content,
            spam_status,
        )

    def edit_post(self, post_id: int, content: str) -> Post | None:
        clean_content = content.strip()
        spam_status = self._check_spam(clean_content)

        return self.repo.update_post(
            post_id,
            clean_content,
            spam_status,
        )

    def remove_post(self, post_id: int) -> bool:
        return bool(self.repo.delete_post(post_id))

    def follow_author(self, follower_id: int, author_id: int) -> None:
        if not self.repo.get_user(follower_id) or not self.repo.get_user(author_id):
            raise LookupError("user not found")

        if follower_id == author_id:
            raise ValueError("cannot follow yourself")

        self.repo.follow(follower_id, author_id)

    def like_post(self, user_id: int, post_id: int) -> None:
        if not self.repo.get_user(user_id) or not self.repo.get_post(post_id):
            raise LookupError("user or post not found")

        self.repo.like(user_id, post_id)

