import os

from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError


MONGO_URL = os.environ.get("MONGO_URL", "mongodb://mongo:27017/lumos_fastumi_manager")
DB_NAME = os.environ.get("MONGO_DB", "lumos_fastumi_manager")


INDEX_SPECS = {
    "audit_log": [
        {"key": {"created_at": 1}, "name": "created_at_1"},
        {"key": {"operator_id": 1}, "name": "operator_id_1"},
        {"key": {"tenant_id": 1}, "name": "tenant_id_1"},
        {"key": {"path": 1, "created_at": -1}, "name": "path_1_created_at_-1"},
        {
            "key": {"tenant_id": 1, "created_at": -1},
            "name": "idx_audit_tenant_created_at",
        },
        {
            "key": {"tenant_id": 1, "module": 1, "created_at": -1},
            "name": "idx_audit_tenant_module_created_at",
        },
        {
            "key": {"tenant_id": 1, "path": 1, "created_at": -1},
            "name": "idx_audit_tenant_path_created_at",
        },
        {
            "key": {"tenant_id": 1, "operator_email": 1, "created_at": -1},
            "name": "idx_audit_tenant_operator_created_at",
        },
    ],
    "permission": [
        {"key": {"code": 1}, "name": "code_1", "unique": True},
    ],
    "role": [
        {"key": {"code": 1}, "name": "code_1", "unique": True},
    ],
    "task": [
        {"key": {"project_id": 1}, "name": "project_id_1"},
        {"key": {"created_at": 1}, "name": "created_at_1"},
        {"key": {"priority": 1}, "name": "priority_1"},
        {"key": {"tag_ids": 1}, "name": "tag_ids_1"},
        {
            "key": {"out_task_id": 1},
            "name": "uniq_task_out_task_id",
            "unique": True,
            "partialFilterExpression": {"out_task_id": {"$type": "string"}},
        },
        {
            "key": {"tenant_id": 1, "status": 1, "assigned_supervisor_emails": 1},
            "name": "idx_task_tenant_status_assigned_supervisor",
        },
        {
            "key": {"tenant_id": 1, "status": 1, "created_at": -1},
            "name": "idx_task_tenant_status_created",
        },
        {
            "key": {"tenant_id": 1, "project_id": 1},
            "name": "idx_task_tenant_project",
        },
        {
            "key": {"tenant_id": 1, "out_task_id": 1},
            "name": "idx_task_tenant_out_task_id",
            "partialFilterExpression": {"out_task_id": {"$type": "string"}},
        },
        {
            "key": {"tenant_id": 1, "status": 1, "project_id": 1, "created_at": -1},
            "name": "idx_task_tenant_status_project_created",
        },
        {
            "key": {"tenant_id": 1, "status": 1, "task_type": 1, "created_at": -1},
            "name": "idx_task_tenant_status_type_created",
        },
        {
            "key": {
                "tenant_id": 1,
                "status": 1,
                "dispatch_status": 1,
                "created_at": -1,
            },
            "name": "idx_task_tenant_status_dispatch_created",
        },
        {
            "key": {
                "tenant_id": 1,
                "status": 1,
                "assigned_supervisor_emails": 1,
                "dispatch_status": 1,
                "created_at": -1,
            },
            "name": "idx_task_tenant_status_supervisor_dispatch_created",
        },
        {
            "key": {"tenant_id": 1, "gt_id": 1},
            "name": "idx_task_tenant_gt_id",
        },
        {
            "key": {"tenant_id": 1, "gt_status": 1},
            "name": "idx_task_tenant_gt_status",
        },
        {
            "key": {
                "tenant_id": 1,
                "status": 1,
                "gt_status": 1,
                "gt_id": 1,
                "pipeline_priority": -1,
                "created_at": -1,
            },
            "name": "idx_task_tenant_gt_pipeline_priority",
        },
    ],
    "task_gt": [
        {"key": {"task_id": 1}, "name": "task_id_1"},
        {"key": {"data_id": 1}, "name": "data_id_1"},
        {"key": {"tenant_id": 1}, "name": "tenant_id_1"},
        {
            "key": {"tenant_id": 1, "task_id": 1, "created_at": -1},
            "name": "idx_gt_tenant_task_created",
        },
        {
            "key": {"tenant_id": 1, "out_task_id": 1, "created_at": -1},
            "name": "idx_gt_tenant_out_task_created",
            "partialFilterExpression": {"out_task_id": {"$type": "string"}},
        },
        {
            "key": {"tenant_id": 1, "data_id": 1, "created_at": -1},
            "name": "idx_gt_tenant_data_created",
        },
    ],
    "sub_task": [
        {"key": {"task_id": 1}, "name": "task_id_1"},
        {"key": {"tag_ids": 1}, "name": "tag_ids_1"},
        {
            "key": {
                "tenant_id": 1,
                "status": 1,
                "start_date": 1,
                "user": 1,
                "task_id": 1,
            },
            "name": "idx_stats_tenant_status_start_user_task",
        },
    ],
    "task_stats": [
        {"key": {"task_id": 1}, "name": "uniq_task_stats_task_id", "unique": True},
        {
            "key": {"out_task_id": 1},
            "name": "uniq_task_stats_out_task_id",
            "unique": True,
            "partialFilterExpression": {"out_task_id": {"$type": "string"}},
        },
        {
            "key": {"tenant_id": 1, "task_id": 1},
            "name": "idx_task_stats_tenant_task",
        },
        {
            "key": {"tenant_id": 1, "out_task_id": 1},
            "name": "idx_task_stats_tenant_out_task_id",
            "partialFilterExpression": {"out_task_id": {"$type": "string"}},
        },
        {
            "key": {"tenant_id": 1, "current_evaluate_pass_data_count": -1},
            "name": "idx_task_stats_tenant_evaluate_pass_count",
        },
        {
            "key": {
                "tenant_id": 1,
                "current_evaluate_pass_data_count": -1,
                "task_id": 1,
            },
            "name": "idx_task_stats_tenant_evaluate_pass_task",
        },
    ],
    "sub_task_stats": [
        {
            "key": {"sub_task_id": 1},
            "name": "uniq_sub_task_stats_sub_task_id",
            "unique": True,
        },
        {
            "key": {"tenant_id": 1, "sub_task_id": 1},
            "name": "idx_sub_task_stats_tenant_sub_task",
        },
        {
            "key": {"tenant_id": 1, "task_id": 1},
            "name": "idx_sub_task_stats_tenant_task",
        },
        {
            "key": {"tenant_id": 1, "out_task_id": 1},
            "name": "idx_sub_task_stats_tenant_out_task_id",
            "partialFilterExpression": {"out_task_id": {"$type": "string"}},
        },
    ],
    "data": [
        {"key": {"task_id": 1}, "name": "task_id_1"},
        {"key": {"sub_task_id": 1}, "name": "sub_task_id_1"},
        {"key": {"user": 1}, "name": "user_1"},
        {"key": {"tenant_id": 1}, "name": "tenant_id_1"},
        {"key": {"created_at": 1}, "name": "created_at_1"},
        {"key": {"out_task_id": 1}, "name": "out_task_id_1"},
        {"key": {"task_type": 1}, "name": "task_type_1"},
        {"key": {"task_usage_type": 1}, "name": "task_usage_type_1"},
        {"key": {"is_lumos": 1}, "name": "is_lumos_1"},
        {
            "key": {"tenant_id": 1, "created_at": -1},
            "name": "idx_tenant_created_at",
        },
        {
            "key": {"tenant_id": 1, "user": 1},
            "name": "idx_data_tenant_user",
        },
        {
            "key": {"tenant_id": 1, "project_id": 1},
            "name": "idx_data_tenant_project",
        },
        {
            "key": {"tenant_id": 1, "collect_at": -1},
            "name": "tenant_id_1_collect_at_-1",
        },
        {
            "key": {"tenant_id": 1, "out_task_id": 1},
            "name": "idx_data_tenant_out_task_id",
        },
        {
            "key": {"out_task_id": 1, "tenant_id": 1},
            "name": "out_task_id_1_tenant_id_1",
        },
        {
            "key": {"tenant_id": 1, "task_id": 1},
            "name": "idx_data_tenant_task",
        },
        {"key": {"task_id": 1, "tenant_id": 1}, "name": "task_id_1_tenant_id_1"},
        {
            "key": {"sub_task_id": 1, "tenant_id": 1},
            "name": "sub_task_id_1_tenant_id_1",
        },
        {
            "key": {"evaluate_status": 1, "created_at": -1},
            "name": "evaluate_status_1_created_at_-1",
        },
        {
            "key": {"urdf_acone": 1, "created_at": -1},
            "name": "urdf_acone_1_created_at_-1",
        },
        {
            "key": {
                "is_lumos": 1,
                "upload_tos": 1,
                "offline_dispatch_status": 1,
                "offline_dispatch_retry_count": 1,
                "offline_dispatch_lease_expire_at": 1,
                "created_at": 1,
            },
            "name": "idx_lumos_offline_dispatch",
        },
        {
            "key": {
                "upload_tos": 1,
                "offline_dispatch_status": 1,
                "offline_dispatch_retry_count": 1,
                "offline_dispatch_lease_expire_at": 1,
                "created_at": 1,
            },
            "name": "upload_tos_1_offline_dispatch_status_1_offline_dispatch_retry_count_1_offline_dispatch_lease_expire_at_1_created_at_1",
        },
        {
            "key": {
                "is_lumos": 1,
                "task_usage_type": 1,
                "baseline0": 1,
                "baseline1": 1,
                "collect_at": -1,
                "_id": -1,
            },
            "name": "idx_public_query_lumos_usage_baseline_collect_id",
        },
        {
            "key": {
                "tenant_id": 1,
                "status": 1,
                "task_usage_type": 1,
                "collect_at": -1,
                "created_at": -1,
            },
            "name": "idx_stats_tenant_status_usage_collect_created",
        },
        {
            "key": {
                "tenant_id": 1,
                "status": 1,
                "task_usage_type": 1,
                "project_id": 1,
            },
            "name": "idx_stats_tenant_status_usage_project",
        },
        {
            "key": {
                "tenant_id": 1,
                "status": 1,
                "task_usage_type": 1,
                "sub_task_id": 1,
                "baseline0": 1,
            },
            "name": "idx_stats_tenant_status_usage_subtask_baseline0",
        },
        {
            "key": {"tenant_id": 1, "session_path": 1},
            "name": "uniq_normal_tenant_session_path",
            "unique": True,
            "partialFilterExpression": {"status": "NORMAL"},
        },
        {
            "key": {"tenant_id": 1, "collect_at": -1, "created_at": -1},
            "name": "idx_normal_tenant_collect_created_at",
            "partialFilterExpression": {"status": "NORMAL"},
        },
        {
            "key": {"tenant_id": 1, "collect_at": -1, "_id": -1},
            "name": "idx_normal_tenant_collect_id",
            "partialFilterExpression": {"status": "NORMAL"},
        },
        {
            "key": {
                "tenant_id": 1,
                "task_id": 1,
                "evaluate_status": 1,
                "pipeline_stage": 1,
                "pipeline_dispatch_status": 1,
            },
            "name": "idx_data_pipeline_task_claim",
        },
        {
            "key": {"tenant_id": 1, "task_id": 1, "pipeline_gt_id": 1},
            "name": "idx_data_pipeline_task_gt",
        },
    ],
    "pipeline_run_history": [
        {"key": {"tenant_id": 1}, "name": "tenant_id_1"},
        {"key": {"task_id": 1}, "name": "task_id_1"},
        {"key": {"data_id": 1}, "name": "data_id_1"},
        {"key": {"pipeline_batch_id": 1}, "name": "pipeline_batch_id_1"},
        {"key": {"gt_id": 1}, "name": "gt_id_1"},
        {
            "key": {"tenant_id": 1, "data_id": 1, "created_at": -1},
            "name": "idx_pipeline_history_tenant_data_created",
        },
        {
            "key": {"tenant_id": 1, "task_id": 1, "created_at": -1},
            "name": "idx_pipeline_history_tenant_task_created",
        },
        {
            "key": {
                "tenant_id": 1,
                "task_id": 1,
                "pipeline_batch_id": -1,
                "created_at": -1,
            },
            "name": "idx_pipeline_history_tenant_task_pipeline_batch_created",
        },
        {
            "key": {
                "tenant_id": 1,
                "data_id": 1,
                "pipeline_dispatch_status": 1,
                "created_at": -1,
            },
            "name": "idx_pipeline_history_tenant_data_status_created",
        },
        {
            "key": {
                "tenant_id": 1,
                "task_id": 1,
                "data_id": 1,
                "pipeline_batch_id": 1,
            },
            "name": "uniq_pipeline_history_tenant_task_data_pipeline_batch",
            "unique": True,
        },
    ],
    "public_query_export_record": [
        {
            "key": {"tenant_id": 1, "created_at": -1},
            "name": "idx_tenant_created_at",
        },
        {"key": {"status": 1, "created_at": -1}, "name": "status_1_created_at_-1"},
    ],
    "public_query_vepfs_download_task": [
        {
            "key": {"export_record_id": 1, "bucket": 1, "session_path": 1},
            "name": "uniq_export_bucket_session",
            "unique": True,
        },
        {
            "key": {"export_record_id": 1, "status": 1},
            "name": "export_record_id_1_status_1",
        },
        {
            "key": {"status": 1, "lease_expire_at": 1, "created_at": 1},
            "name": "status_1_lease_expire_at_1_created_at_1",
        },
    ],
    "statistics_cache": [
        {
            "key": {"tenant_id": 1, "cache_key": 1},
            "name": "uniq_tenant_cache_key",
            "unique": True,
        },
        {"key": {"generated_at": -1}, "name": "generated_at_-1"},
    ],
    "delivery": [
        {"key": {"company": 1, "tenant_id": 1}, "name": "company_1_tenant_id_1"},
        {"key": {"mobile": 1, "tenant_id": 1}, "name": "mobile_1_tenant_id_1"},
        {"key": {"email": 1, "tenant_id": 1}, "name": "email_1_tenant_id_1"},
        {"key": {"status": 1, "create_time": 1}, "name": "status_1_create_time_1"},
    ],
    "delivery_record": [
        {"key": {"session_path": 1}, "name": "session_path_1"},
        {
            "key": {"tenant_id": 1, "company": 1, "session_path": 1},
            "name": "tenant_id_1_company_1_session_path_1",
        },
        {
            "key": {"tenant_id": 1, "mobile": 1, "session_path": 1},
            "name": "tenant_id_1_mobile_1_session_path_1",
        },
        {
            "key": {"tenant_id": 1, "email": 1, "session_path": 1},
            "name": "tenant_id_1_email_1_session_path_1",
        },
        {
            "key": {"delivery_id": 1, "out_task_id": 1},
            "name": "delivery_id_1_out_task_id_1",
        },
        {
            "key": {"delivery_id": 1, "session_path": 1},
            "name": "delivery_id_1_session_path_1",
        },
    ],
    "offline_delivery": [
        {"key": {"tenant_id": 1, "order_id": 1}, "name": "tenant_id_1_order_id_1"},
        {"key": {"tenant_id": 1, "company": 1}, "name": "tenant_id_1_company_1"},
        {"key": {"tenant_id": 1, "mobile": 1}, "name": "tenant_id_1_mobile_1"},
        {
            "key": {"tenant_id": 1, "status": 1, "created_at": -1},
            "name": "tenant_id_1_status_1_created_at_-1",
        },
    ],
    "offline_delivery_record": [
        {
            "key": {"offline_delivery_id": 1, "out_task_id": 1},
            "name": "offline_delivery_id_1_out_task_id_1",
        },
        {
            "key": {"offline_delivery_id": 1, "session_path": 1},
            "name": "offline_delivery_id_1_session_path_1",
        },
        {
            "key": {"tenant_id": 1, "session_path": 1},
            "name": "tenant_id_1_session_path_1",
        },
        {
            "key": {"tenant_id": 1, "order_id": 1},
            "name": "tenant_id_1_order_id_1",
        },
    ],
    "diagnostic_category": [
        {"key": {"tenant_id": 1}, "name": "tenant_id_1"},
        {"key": {"parent_id": 1}, "name": "parent_id_1"},
    ],
    "diagnostic_problem": [
        {"key": {"tenant_id": 1}, "name": "tenant_id_1"},
        {"key": {"category_id": 1}, "name": "category_id_1"},
    ],
    "diagnostic_usage_record": [
        {"key": {"tenant_id": 1}, "name": "tenant_id_1"},
        {"key": {"user_id": 1}, "name": "user_id_1"},
        {"key": {"tenant_id": 1, "used_at": -1}, "name": "tenant_id_1_used_at_-1"},
        {
            "key": {"tenant_id": 1, "user_id": 1, "used_at": -1},
            "name": "tenant_id_1_user_id_1_used_at_-1",
        },
    ],
    "tag": [
        {"key": {"tenant_id": 1, "path": 1}, "name": "tenant_id_1_path_1"},
        {"key": {"tenant_id": 1, "parent_id": 1}, "name": "tenant_id_1_parent_id_1"},
        {"key": {"tenant_id": 1, "code": 1}, "name": "tenant_id_1_code_1"},
    ],
    "team": [
        {"key": {"tenant_id": 1}, "name": "tenant_id_1"},
        {"key": {"team_leader_email": 1}, "name": "team_leader_email_1"},
        {"key": {"group_leader_email": 1}, "name": "group_leader_email_1"},
    ],
    "tenant": [
        {"key": {"name": 1}, "name": "name_1", "unique": True},
        {
            "key": {"code": 1},
            "name": "code_1",
            "unique": True,
            "partialFilterExpression": {"code": {"$type": "string"}},
        },
    ],
    "task_dispatch_binding": [
        {"key": {"machine_id": 1}, "name": "machine_id_1"},
        {"key": {"lease_expire_at": 1}, "name": "lease_expire_at_1"},
        {"key": {"task_id": 1}, "name": "uniq_task_dispatch_binding", "unique": True},
    ],
    "ticket": [
        {"key": {"tenant_id": 1}, "name": "tenant_id_1"},
        {"key": {"ticket_no": 1}, "name": "ticket_no_1", "unique": True},
        {"key": {"reporter_id": 1}, "name": "reporter_id_1"},
        {"key": {"status": 1}, "name": "status_1"},
        {"key": {"stages.assignee_id": 1}, "name": "stages.assignee_id_1"},
        {
            "key": {"tenant_id": 1, "status": 1, "created_at": -1},
            "name": "tenant_id_1_status_1_created_at_-1",
        },
    ],
    "ticket_notify_state": [
        {
            "key": {"tenant_id": 1, "user_id": 1},
            "name": "tenant_id_1_user_id_1",
            "unique": True,
        },
        {"key": {"tenant_id": 1}, "name": "tenant_id_1"},
        {"key": {"user_id": 1}, "name": "user_id_1"},
    ],
    "tos_config": [
        {"key": {"tenant_id": 1}, "name": "tenant_id_1"},
        {"key": {"tenant_id": 1, "status": 1}, "name": "tenant_id_1_status_1"},
    ],
}


def resolve_database_name(client):
    default_db = client.get_default_database()
    if default_db is not None:
        return default_db.name
    return DB_NAME


def ensure_indexes(collection, index_specs):
    existing_names = set()
    existing_equivalent_specs = {}
    for idx in collection.list_indexes():
        existing_names.add(idx["name"])
        key = tuple(idx.get("key", {}).items())
        options = {
            option: idx[option]
            for option in ("unique", "partialFilterExpression", "sparse")
            if option in idx
        }
        existing_equivalent_specs[(key, repr(sorted(options.items())))] = idx["name"]

    created = 0
    skipped = 0
    failed = 0

    for spec in index_specs:
        spec = dict(spec)
        index_name = spec.pop("name")
        index_keys = list(spec.pop("key").items())

        if index_name in existing_names:
            print("  skip:", index_name)
            skipped += 1
            continue

        equivalent_key = (
            tuple(index_keys),
            repr(
                sorted(
                    {
                        option: spec[option]
                        for option in ("unique", "partialFilterExpression", "sparse")
                        if option in spec
                    }.items()
                )
            ),
        )
        equivalent_name = existing_equivalent_specs.get(equivalent_key)
        if equivalent_name:
            print(
                "  skip equivalent:", index_name, "already exists as", equivalent_name
            )
            skipped += 1
            continue

        print("  create:", index_name)
        try:
            collection.create_index(index_keys, name=index_name, **spec)
            created += 1
        except DuplicateKeyError as exc:
            print("  failed duplicate:", index_name, exc.details or str(exc))
            failed += 1

    return created, skipped, failed


def main():
    client = MongoClient(MONGO_URL)
    try:
        db_name = resolve_database_name(client)
        database = client[db_name]

        print("MONGO_URL={}".format(MONGO_URL))
        print("DB_NAME={}".format(db_name))

        total_created = 0
        total_skipped = 0
        total_failed = 0
        total_collections = 0

        for collection_name in sorted(INDEX_SPECS.keys()):
            print("\n== {} ==".format(collection_name))
            collection = database[collection_name]
            created, skipped, failed = ensure_indexes(
                collection, INDEX_SPECS[collection_name]
            )
            total_created += created
            total_skipped += skipped
            total_failed += failed
            total_collections += 1

        print("\n处理完成")
        print("集合数: {}".format(total_collections))
        print("新建索引数: {}".format(total_created))
        print("已存在跳过数: {}".format(total_skipped))
        print("失败跳过数: {}".format(total_failed))
    finally:
        client.close()


if __name__ == "__main__":
    main()
