"""Feedback and Query History service with PostgreSQL storage."""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

import numpy as np
from sqlalchemy import select, func, desc, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.db_models import QueryHistoryModel, UserFeedbackModel
from app.services.database import get_session

logger = logging.getLogger(__name__)


class FeedbackService:
    """Service for managing query history and user feedback."""

    async def record_query(
        self,
        session_id: Optional[str],
        user_query: str,
        generated_sql: str,
        execution_success: bool,
        result_count: int = 0,
        execution_time_ms: int = 0,
        llm_score: float = 0.0,
        error_message: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        target_id: Optional[str] = None,
    ) -> str:
        """Record a query execution in history.

        Returns:
            Query history ID (UUID string)
        """
        from uuid import UUID

        async with await get_session() as session:
            # Auto-golden 비활성화: 사용자가 명시적으로 지정한 경우에만 golden으로 마킹
            # (submit_feedback에서 corrected_sql 제공 시 또는 높은 rating 시 golden 마킹됨)
            is_golden = False

            query_history = QueryHistoryModel(
                session_id=session_id,
                user_query=user_query,
                generated_sql=generated_sql,
                execution_success=execution_success,
                result_count=result_count,
                execution_time_ms=execution_time_ms,
                llm_score=llm_score,
                is_golden=is_golden,
                error_message=error_message,
                metadata_=metadata or {},
                target_id=UUID(target_id) if target_id else None,
            )
            session.add(query_history)
            await session.commit()
            await session.refresh(query_history)

            return str(query_history.id)

    async def get_query_history(
        self,
        limit: int = 50,
        offset: int = 0,
        session_id: Optional[str] = None,
        golden_only: bool = False,
        target_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Get query execution history."""
        async with await get_session() as session:
            query = select(QueryHistoryModel)

            conditions = []
            if session_id:
                conditions.append(QueryHistoryModel.session_id == session_id)
            if golden_only:
                conditions.append(QueryHistoryModel.is_golden == True)
            if target_id:
                conditions.append(QueryHistoryModel.target_id == target_id)

            if conditions:
                query = query.where(and_(*conditions))

            query = query.order_by(desc(QueryHistoryModel.created_at))
            query = query.offset(offset).limit(limit)

            result = await session.execute(query)
            histories = result.scalars().all()

            # Get feedback for each history item
            history_list = []
            for h in histories:
                h_dict = h.to_dict()
                # Get latest feedback rating
                fb_result = await session.execute(
                    select(UserFeedbackModel)
                    .where(UserFeedbackModel.query_history_id == h.id)
                    .order_by(desc(UserFeedbackModel.created_at))
                    .limit(1)
                )
                feedback = fb_result.scalar_one_or_none()
                h_dict["user_rating"] = feedback.rating if feedback else None
                history_list.append(h_dict)

            return history_list

    async def get_query_by_id(self, query_id: str) -> Optional[Dict[str, Any]]:
        """Get a single query history item by ID."""
        async with await get_session() as session:
            result = await session.execute(
                select(QueryHistoryModel).where(QueryHistoryModel.id == UUID(query_id))
            )
            query_history = result.scalar_one_or_none()

            if not query_history:
                return None

            return query_history.to_dict()

    async def submit_feedback(
        self,
        query_id: str,
        rating: Optional[int] = None,
        is_correct: bool = True,
        feedback_type: Optional[str] = None,
        comment: Optional[str] = None,
        corrected_sql: Optional[str] = None,
        correction_reason: Optional[str] = None,
        detailed_scores: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Submit user feedback for a query."""
        async with await get_session() as session:
            # Check if query exists
            result = await session.execute(
                select(QueryHistoryModel).where(QueryHistoryModel.id == UUID(query_id))
            )
            query_history = result.scalar_one_or_none()

            if not query_history:
                raise ValueError(f"Query not found: {query_id}")

            # Create feedback
            feedback = UserFeedbackModel(
                query_history_id=UUID(query_id),
                rating=rating,
                is_correct=is_correct,
                feedback_type=feedback_type,
                comment=comment,
                corrected_sql=corrected_sql,
                correction_reason=correction_reason,
                detailed_scores=detailed_scores or {},
            )
            session.add(feedback)

            # Update golden status based on feedback
            # If user provides corrected_sql, mark as golden (user took time to correct it)
            if corrected_sql and corrected_sql.strip():
                query_history.is_golden = True
            elif rating is not None:
                if rating >= 4 and is_correct:
                    query_history.is_golden = True
                elif rating <= 2:
                    query_history.is_golden = False

            await session.commit()
            await session.refresh(feedback)

            return feedback.to_dict()

    async def get_feedback(self, query_id: str) -> List[Dict[str, Any]]:
        """Get all feedback for a query."""
        async with await get_session() as session:
            result = await session.execute(
                select(UserFeedbackModel)
                .where(UserFeedbackModel.query_history_id == UUID(query_id))
                .order_by(desc(UserFeedbackModel.created_at))
            )
            feedbacks = result.scalars().all()

            return [f.to_dict() for f in feedbacks]

    async def get_golden_examples(
        self,
        limit: int = 10,
        target_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Get golden examples for few-shot prompting.

        If a corrected_sql exists in user_feedback, use that instead of generated_sql.
        This ensures that user corrections are actually used for future queries.

        NOTE: Only user-corrected examples are returned.
        Auto-scored examples (high llm_score) are no longer included to prevent
        unvalidated patterns from overriding domain knowledge in SQL generation.
        """
        async with await get_session() as session:
            golden_list = []
            seen_ids = set()

            # === PRIORITY 1: User-corrected examples (most valuable) ===
            # Find all feedback entries with corrected_sql
            corrected_feedback_result = await session.execute(
                select(UserFeedbackModel)
                .where(
                    and_(
                        UserFeedbackModel.corrected_sql.isnot(None),
                        UserFeedbackModel.corrected_sql != ""
                    )
                )
                .order_by(desc(UserFeedbackModel.created_at))
            )
            corrected_feedbacks = corrected_feedback_result.scalars().all()

            # Get the corresponding QueryHistory for each corrected feedback
            for feedback in corrected_feedbacks:
                if len(golden_list) >= limit:
                    break

                # Build conditions for target_id filter
                conditions = [
                    QueryHistoryModel.id == feedback.query_history_id,
                    QueryHistoryModel.is_golden == True
                ]
                if target_id:
                    conditions.append(QueryHistoryModel.target_id == target_id)

                query_result = await session.execute(
                    select(QueryHistoryModel)
                    .where(and_(*conditions))
                )
                query_history = query_result.scalar_one_or_none()

                if query_history and query_history.id not in seen_ids:
                    seen_ids.add(query_history.id)
                    golden_list.append({
                        "user_query": query_history.user_query,
                        "generated_sql": feedback.corrected_sql,  # Use corrected SQL
                        "score": query_history.llm_score,
                        "is_corrected": True,
                        "correction_reason": feedback.correction_reason,
                    })
                    logger.debug(
                        f"[GOLDEN] Added user-corrected example: "
                        f"'{query_history.user_query[:50]}...' -> corrected_sql"
                    )

            # NOTE: Priority 2 (auto-scored examples) 제거됨
            # 사용자가 검증하지 않은 auto-scored 샘플이 domain knowledge를 override하는 문제 방지

            # Log summary
            logger.info(
                f"[GOLDEN_EXAMPLES] Retrieved {len(golden_list)} user-corrected examples"
            )

            return golden_list

    async def get_similar_golden_examples(
        self,
        user_query: str,
        limit: int = 3,
        min_similarity: float = 0.5,
        only_user_corrected: bool = True,
    ) -> List[Dict[str, Any]]:
        """Get golden examples similar to the user query using semantic similarity.

        This uses OpenAI embeddings to find semantically similar past queries,
        enabling more relevant few-shot examples for query generation.

        NOTE: By default, only user-corrected examples are returned to prevent
        auto-scored samples from overriding domain knowledge context.

        Args:
            user_query: Current user question
            limit: Maximum number of examples to return
            min_similarity: Minimum cosine similarity threshold (0.0 to 1.0), default 0.5
            only_user_corrected: If True, only return user-corrected examples (default True)

        Returns:
            List of similar golden examples with similarity scores
        """
        from openai import OpenAI

        settings = get_settings()
        client = OpenAI(api_key=settings.openai_api_key)

        # Get all golden examples first (now only returns user-corrected examples)
        all_golden = await self.get_golden_examples(limit=50)  # Get up to 50 for comparison

        # Filter by only_user_corrected if needed (get_golden_examples now only returns user-corrected)
        if only_user_corrected:
            all_golden = [g for g in all_golden if g.get("is_corrected", False)]

        if not all_golden:
            logger.info("No user-corrected golden examples found for similarity search")
            return []

        logger.info(f"Found {len(all_golden)} user-corrected golden examples, computing similarities...")

        # Compute embedding for user query
        user_response = client.embeddings.create(
            input=user_query,
            model=settings.embedding_model,
        )
        user_embedding = np.array(user_response.data[0].embedding)

        # Compute embeddings for all golden example queries
        golden_queries = [g["user_query"] for g in all_golden]
        golden_response = client.embeddings.create(
            input=golden_queries,
            model=settings.embedding_model,
        )

        # Calculate cosine similarity for each
        similarities: List[Tuple[int, float]] = []
        for i, data in enumerate(golden_response.data):
            golden_embedding = np.array(data.embedding)
            # Cosine similarity
            similarity = np.dot(user_embedding, golden_embedding) / (
                np.linalg.norm(user_embedding) * np.linalg.norm(golden_embedding)
            )
            if similarity >= min_similarity:
                similarities.append((i, float(similarity)))

        # Sort by similarity (descending) and take top-k
        similarities.sort(key=lambda x: x[1], reverse=True)
        top_similar = similarities[:limit]

        # Build result with similarity scores
        result = []
        for idx, similarity in top_similar:
            example = all_golden[idx].copy()
            example["similarity"] = round(similarity, 4)
            result.append(example)

        # Log the results
        if result:
            logger.info(f"=== Similar Golden Examples for Few-Shot ===")
            logger.info(f"User Query: {user_query[:100]}...")
            for i, ex in enumerate(result):
                reason_text = f" | Reason: {ex['correction_reason'][:40]}..." if ex.get('correction_reason') else ""
                logger.info(
                    f"  [{i+1}] Similarity: {ex['similarity']:.2%} | "
                    f"Query: {ex['user_query'][:60]}... | "
                    f"Corrected: {ex.get('is_corrected', False)}{reason_text}"
                )
            logger.info(f"============================================")
        else:
            logger.info(f"No similar golden examples found (min_similarity={min_similarity})")

        return result

    async def get_statistics(self, target_id: Optional[str] = None) -> Dict[str, Any]:
        """Get feedback statistics for dashboard."""
        async with await get_session() as session:
            # Base condition for target_id filtering
            base_condition = QueryHistoryModel.target_id == target_id if target_id else True

            # Total queries
            total_query = select(func.count()).select_from(QueryHistoryModel)
            if target_id:
                total_query = total_query.where(base_condition)
            total_result = await session.execute(total_query)
            total_queries = total_result.scalar() or 0

            # Success rate
            success_query = select(func.count()).select_from(QueryHistoryModel).where(
                QueryHistoryModel.execution_success == True
            )
            if target_id:
                success_query = success_query.where(QueryHistoryModel.target_id == target_id)
            success_result = await session.execute(success_query)
            success_count = success_result.scalar() or 0

            # Golden examples count
            golden_query = select(func.count()).select_from(QueryHistoryModel).where(
                QueryHistoryModel.is_golden == True
            )
            if target_id:
                golden_query = golden_query.where(QueryHistoryModel.target_id == target_id)
            golden_result = await session.execute(golden_query)
            golden_count = golden_result.scalar() or 0

            # Average LLM score
            avg_score_query = select(func.avg(QueryHistoryModel.llm_score)).select_from(QueryHistoryModel)
            if target_id:
                avg_score_query = avg_score_query.where(QueryHistoryModel.target_id == target_id)
            avg_score_result = await session.execute(avg_score_query)
            avg_llm_score = avg_score_result.scalar() or 0.0

            # Average user rating (joined with query_history for target filtering)
            if target_id:
                avg_rating_query = (
                    select(func.avg(UserFeedbackModel.rating))
                    .select_from(UserFeedbackModel)
                    .join(QueryHistoryModel, UserFeedbackModel.query_history_id == QueryHistoryModel.id)
                    .where(
                        and_(
                            UserFeedbackModel.rating.isnot(None),
                            QueryHistoryModel.target_id == target_id
                        )
                    )
                )
            else:
                avg_rating_query = (
                    select(func.avg(UserFeedbackModel.rating))
                    .select_from(UserFeedbackModel)
                    .where(UserFeedbackModel.rating.isnot(None))
                )
            avg_rating_result = await session.execute(avg_rating_query)
            avg_user_rating = avg_rating_result.scalar() or 0.0

            # Feedback count (joined with query_history for target filtering)
            if target_id:
                feedback_count_query = (
                    select(func.count())
                    .select_from(UserFeedbackModel)
                    .join(QueryHistoryModel, UserFeedbackModel.query_history_id == QueryHistoryModel.id)
                    .where(QueryHistoryModel.target_id == target_id)
                )
            else:
                feedback_count_query = select(func.count()).select_from(UserFeedbackModel)
            feedback_count_result = await session.execute(feedback_count_query)
            feedback_count = feedback_count_result.scalar() or 0

            return {
                "total_queries": total_queries,
                "success_count": success_count,
                "success_rate": (success_count / total_queries * 100) if total_queries > 0 else 0,
                "golden_count": golden_count,
                "avg_llm_score": round(avg_llm_score, 3),
                "avg_user_rating": round(avg_user_rating, 2),
                "feedback_count": feedback_count,
            }

    async def mark_as_golden(self, query_id: str, is_golden: bool = True) -> bool:
        """Mark/unmark a query as golden example."""
        async with await get_session() as session:
            result = await session.execute(
                select(QueryHistoryModel).where(QueryHistoryModel.id == UUID(query_id))
            )
            query_history = result.scalar_one_or_none()

            if not query_history:
                return False

            query_history.is_golden = is_golden
            await session.commit()
            return True


# Global service instance
_feedback_service: Optional[FeedbackService] = None


def get_feedback_service() -> FeedbackService:
    """Get the global feedback service instance."""
    global _feedback_service
    if _feedback_service is None:
        _feedback_service = FeedbackService()
    return _feedback_service
