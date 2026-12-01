# -*- coding: utf-8 -*-
"""数据库层兼容门面 - 具体实现拆分到 models.db_core 与各领域模块

保留原有 `from models.database import ...` 的导入方式。
"""
from models.db_core import (  # noqa: F401
    get_db,
    init_db,
    SCHEMA_VERSION,
    get_setting,
    set_setting,
    get_language,
    get_levels,
    get_current_level,
    _db_version,
    _backup_before_migration,
    _restore_backup,
    _prune_migration_backups,
    _create_schema,
    _word_scope,
    _due_clause,
    _now_text,
)

from models.words import (  # noqa: F401
    get_today_review_words,
    get_today_reviewed_word_ids,
    get_due_review_words_for_quota,
    get_new_words,
    mark_word_known,
    mark_word_mastered,
    get_today_progress,
    get_word_stats,
    get_fsrs_stats,
    get_leech_words,
    get_mastered_words,
    reset_word_schedule,
    pause_word,
    get_next_due_review,
    get_review_queue_status,
    get_adaptive_words,
    record_word_answer,
    get_learning_level,
    _elapsed_days,
)

from models.retention import (  # noqa: F401
    RETENTION_BUCKETS,
    get_retention_stats,
    get_review_forecast,
    _retention_bucket,
    _retention_suggestion,
)

from models.study import (  # noqa: F401
    log_study,
    get_study_history,
    get_streak,
    save_listening_record,
    get_listening_stats,
    save_writing_record,
    get_writing_records,
    save_reading_record,
    get_reading_stats,
)

from models.dictionary import (  # noqa: F401
    import_words_from_json,
    search_dict,
    get_random_words,
    import_custom_words,
    count_custom_words,
)

from models.mistakes import (  # noqa: F401
    add_wrong_question,
    get_wrong_questions,
    get_wrong_question_stats,
    mark_wrong_mastered,
    delete_wrong_question,
)

from models.speaking import (  # noqa: F401
    save_speaking_record,
    get_speaking_stats,
    save_speaking_errors,
    get_top_speaking_errors,
    create_dialogue_session,
    get_dialogue_session,
    update_dialogue_session,
    list_dialogue_sessions,
    DIALOGUE_SESSION_LIMIT,
)

from models.cards import (  # noqa: F401
    save_error_card,
    save_writing_error_cards,
    save_quiz_mistakes,
    get_due_review_cards,
    review_error_card,
    get_review_card_stats,
    CARD_INTERVALS,
    _upsert_review_card,
)

from models.ai_content import (  # noqa: F401
    get_cached_explanation,
    save_explanation,
    save_ai_content,
    get_ai_content,
    set_ai_content_feedback,
    list_ai_content,
    get_ai_content_stats,
    get_cached_coach_report,
    save_coach_report,
    _ai_usage_map,
)
