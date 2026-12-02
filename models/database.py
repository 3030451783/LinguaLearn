# -*- coding: utf-8 -*-
"""数据库层兼容门面 - 具体实现拆分到 models.db_core 与各领域模块

保留原有 `from models.database import ...` 的导入方式。
"""
from models.ai_content import (  # noqa: F401
    _ai_usage_map,
    delete_ai_content,
    delete_all_ai_content,
    get_ai_content,
    get_ai_content_stats,
    get_cached_coach_report,
    get_cached_explanation,
    list_ai_content,
    save_ai_content,
    save_coach_report,
    save_explanation,
    set_ai_content_feedback,
)
from models.cards import (  # noqa: F401
    CARD_INTERVALS,
    _upsert_review_card,
    get_due_review_cards,
    get_review_card_stats,
    review_error_card,
    save_error_card,
    save_quiz_mistakes,
    save_writing_error_cards,
)
from models.db_core import (  # noqa: F401
    SCHEMA_VERSION,
    _backup_before_migration,
    _create_schema,
    _db_version,
    _due_clause,
    _now_text,
    _prune_migration_backups,
    _restore_backup,
    _word_scope,
    get_current_level,
    get_db,
    get_language,
    get_levels,
    get_setting,
    init_db,
    set_setting,
)
from models.dictionary import (  # noqa: F401
    count_custom_words,
    get_random_words,
    import_custom_words,
    import_words_from_json,
    search_dict,
)
from models.mistakes import (  # noqa: F401
    add_wrong_question,
    delete_wrong_question,
    get_wrong_question_stats,
    get_wrong_questions,
    mark_wrong_mastered,
)
from models.retention import (  # noqa: F401
    RETENTION_BUCKETS,
    _retention_bucket,
    _retention_suggestion,
    get_retention_stats,
    get_review_forecast,
)
from models.speaking import (  # noqa: F401
    DIALOGUE_SESSION_LIMIT,
    create_dialogue_session,
    get_dialogue_session,
    get_speaking_stats,
    get_top_speaking_errors,
    list_dialogue_sessions,
    save_speaking_errors,
    save_speaking_record,
    update_dialogue_session,
)
from models.study import (  # noqa: F401
    get_checkin_month,
    get_checkin_stats,
    get_listening_stats,
    get_reading_stats,
    get_streak,
    get_study_history,
    get_writing_records,
    log_study,
    save_listening_record,
    save_reading_record,
    save_writing_record,
)
from models.words import (  # noqa: F401
    _elapsed_days,
    get_adaptive_words,
    get_due_review_words_for_quota,
    get_fsrs_stats,
    get_learning_level,
    get_leech_words,
    get_mastered_words,
    get_new_words,
    get_next_due_review,
    get_review_queue_status,
    get_today_progress,
    get_today_review_words,
    get_today_reviewed_word_ids,
    get_word_stats,
    mark_word_known,
    mark_word_mastered,
    pause_word,
    record_word_answer,
    reset_word_schedule,
)
