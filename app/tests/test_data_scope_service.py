import unittest
from types import SimpleNamespace
from unittest.mock import patch

from beanie import PydanticObjectId

from app.core.data_scope import (
    DATA_SCOPE_PROJECT,
    DATA_SCOPE_SELF,
    DATA_SCOPE_SUPERVISED,
    DATA_SCOPE_TEAM,
    DATA_SCOPE_TENANT,
)
from app.services.data_scope_service import DataScopeService, ScopeContext


class AsyncListResult:
    def __init__(self, items):
        self.items = items

    async def to_list(self, length=None):
        return list(self.items)


class FakeUserCollection:
    def __init__(self, items):
        self.items = items

    def find(self, *args, **kwargs):
        return AsyncListResult(self.items)


class DataScopeServiceTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_resolve_effective_data_scopes_defaults_to_self(self):
        current_user = SimpleNamespace(is_superuser=False, roles=["collector"])
        roles = [SimpleNamespace(code="collector", data_scope=None)]

        with patch("app.services.data_scope_service.Role.find") as mock_find:
            mock_find.return_value = AsyncListResult(roles)
            scopes = await DataScopeService.resolve_effective_data_scopes(current_user)

        self.assertEqual(scopes, [DATA_SCOPE_SELF])

    async def test_resolve_effective_data_scopes_unions_roles(self):
        current_user = SimpleNamespace(
            is_superuser=False,
            roles=["supervisor", "team_leader"],
        )
        roles = [
            SimpleNamespace(code="supervisor", data_scope=DATA_SCOPE_PROJECT),
            SimpleNamespace(code="team_leader", data_scope=DATA_SCOPE_SUPERVISED),
        ]

        with patch("app.services.data_scope_service.Role.find") as mock_find:
            mock_find.return_value = AsyncListResult(roles)
            scopes = await DataScopeService.resolve_effective_data_scopes(current_user)

        self.assertEqual(scopes, [DATA_SCOPE_SUPERVISED, DATA_SCOPE_PROJECT])

    async def test_resolve_effective_data_scopes_tenant_short_circuit(self):
        current_user = SimpleNamespace(
            is_superuser=False,
            roles=["collector", "manager"],
        )
        roles = [
            SimpleNamespace(code="collector", data_scope=DATA_SCOPE_SELF),
            SimpleNamespace(code="manager", data_scope=DATA_SCOPE_TENANT),
        ]

        with patch("app.services.data_scope_service.Role.find") as mock_find:
            mock_find.return_value = AsyncListResult(roles)
            scopes = await DataScopeService.resolve_effective_data_scopes(current_user)

        self.assertEqual(scopes, [DATA_SCOPE_TENANT])

    async def test_build_scope_context_collects_team_supervised_and_project(self):
        tenant_id = PydanticObjectId()
        team_id = PydanticObjectId()
        supervised_task_id = PydanticObjectId()
        project_id = PydanticObjectId()
        project_task_id = PydanticObjectId()
        current_user = SimpleNamespace(
            id=PydanticObjectId(),
            tenant_id=tenant_id,
            email="owner@example.com",
            is_superuser=False,
            roles=["group_leader", "team_leader", "supervisor"],
        )
        roles = [
            SimpleNamespace(code="group_leader", data_scope=DATA_SCOPE_TEAM),
            SimpleNamespace(code="team_leader", data_scope=DATA_SCOPE_SUPERVISED),
            SimpleNamespace(code="supervisor", data_scope=DATA_SCOPE_PROJECT),
        ]
        teams = [SimpleNamespace(id=team_id)]
        team_members = [
            {"email": "owner@example.com"},
            {"email": "member@example.com"},
            {"email": "member@example.com"},
        ]
        supervised_docs = [
            {"_id": supervised_task_id, "out_task_id": "OUT-1", "project_id": project_id},
            {"_id": supervised_task_id, "out_task_id": "OUT-1", "project_id": project_id},
        ]
        project_docs = [{"_id": project_id}]
        project_task_docs = [{"_id": project_task_id}]

        with (
            patch("app.services.data_scope_service.Role.find") as mock_role_find,
            patch("app.services.data_scope_service.Team.find") as mock_team_find,
            patch(
                "app.services.data_scope_service.User.get_motor_collection",
                return_value=FakeUserCollection(team_members),
            ),
            patch("app.services.data_scope_service.Task.aggregate") as mock_task_aggregate,
            patch("app.services.data_scope_service.Project.aggregate") as mock_project_aggregate,
        ):
            mock_role_find.return_value = AsyncListResult(roles)
            mock_team_find.return_value = AsyncListResult(teams)
            mock_task_aggregate.side_effect = [
                AsyncListResult(supervised_docs),
                AsyncListResult(project_task_docs),
            ]
            mock_project_aggregate.return_value = AsyncListResult(project_docs)

            context = await DataScopeService.build_scope_context(current_user)

        self.assertEqual(
            context.effective_data_scopes,
            [DATA_SCOPE_TEAM, DATA_SCOPE_SUPERVISED, DATA_SCOPE_PROJECT],
        )
        self.assertEqual(
            context.team_member_emails,
            ["owner@example.com", "member@example.com"],
        )
        self.assertEqual(context.supervised_task_ids, [supervised_task_id, supervised_task_id])
        self.assertEqual(context.supervised_out_task_ids, ["OUT-1"])
        self.assertEqual(context.supervised_project_ids, [project_id])
        self.assertEqual(context.project_ids, [project_id])
        self.assertEqual(context.project_task_ids, [project_task_id])

    async def test_build_resource_scope_filter_for_data_union(self):
        tenant_id = PydanticObjectId()
        task_id = PydanticObjectId()
        project_id = PydanticObjectId()
        context = ScopeContext(
            tenant_id=tenant_id,
            user_id=PydanticObjectId(),
            user_email="owner@example.com",
            effective_data_scopes=[
                DATA_SCOPE_SELF,
                DATA_SCOPE_TEAM,
                DATA_SCOPE_SUPERVISED,
                DATA_SCOPE_PROJECT,
            ],
            team_member_emails=["owner@example.com", "member@example.com"],
            supervised_task_ids=[task_id],
            supervised_out_task_ids=["OUT-1"],
            project_ids=[project_id],
        )

        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            "data",
            context,
        )

        self.assertEqual(
            scope_filter,
            {
                "$and": [
                    {"tenant_id": tenant_id},
                    {
                        "$or": [
                            {"user": "owner@example.com"},
                            {"user": {"$in": ["owner@example.com", "member@example.com"]}},
                            {
                                "$or": [
                                    {"task_id": {"$in": [task_id]}},
                                    {"out_task_id": {"$in": ["OUT-1"]}},
                                ]
                            },
                            {"project_id": {"$in": [project_id]}},
                        ]
                    },
                ]
            },
        )

    async def test_data_self_scope_uses_current_user(self):
        tenant_id = PydanticObjectId()
        context = ScopeContext(
            tenant_id=tenant_id,
            user_id=PydanticObjectId(),
            user_email="collector@example.com",
            effective_data_scopes=[DATA_SCOPE_SELF],
        )

        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            "data",
            context,
        )

        self.assertEqual(
            scope_filter,
            {
                "$and": [
                    {"tenant_id": tenant_id},
                    {"user": "collector@example.com"},
                ]
            },
        )

    async def test_data_team_scope_uses_team_members(self):
        tenant_id = PydanticObjectId()
        context = ScopeContext(
            tenant_id=tenant_id,
            user_id=PydanticObjectId(),
            user_email="leader@example.com",
            effective_data_scopes=[DATA_SCOPE_TEAM],
            team_member_emails=["leader@example.com", "member@example.com"],
        )

        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            "data",
            context,
        )

        self.assertEqual(
            scope_filter,
            {
                "$and": [
                    {"tenant_id": tenant_id},
                    {"user": {"$in": ["leader@example.com", "member@example.com"]}},
                ]
            },
        )

    async def test_task_supervised_scope_uses_task_and_out_task_ids(self):
        tenant_id = PydanticObjectId()
        task_id = PydanticObjectId()
        context = ScopeContext(
            tenant_id=tenant_id,
            user_id=PydanticObjectId(),
            user_email="leader@example.com",
            effective_data_scopes=[DATA_SCOPE_SUPERVISED],
            supervised_task_ids=[task_id],
            supervised_out_task_ids=["OUT-1"],
        )

        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            "task",
            context,
        )

        self.assertEqual(
            scope_filter,
            {
                "$and": [
                    {"tenant_id": tenant_id},
                    {
                        "$or": [
                            {"_id": {"$in": [task_id]}},
                            {"out_task_id": {"$in": ["OUT-1"]}},
                        ]
                    },
                ]
            },
        )

    async def test_task_project_scope_uses_project_ids(self):
        tenant_id = PydanticObjectId()
        project_id = PydanticObjectId()
        context = ScopeContext(
            tenant_id=tenant_id,
            user_id=PydanticObjectId(),
            user_email="supervisor@example.com",
            effective_data_scopes=[DATA_SCOPE_PROJECT],
            project_ids=[project_id],
        )

        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            "task",
            context,
        )

        self.assertEqual(
            scope_filter,
            {
                "$and": [
                    {"tenant_id": tenant_id},
                    {"project_id": {"$in": [project_id]}},
                ]
            },
        )

    async def test_task_supervised_and_project_scopes_are_unioned(self):
        tenant_id = PydanticObjectId()
        task_id = PydanticObjectId()
        project_id = PydanticObjectId()
        context = ScopeContext(
            tenant_id=tenant_id,
            user_id=PydanticObjectId(),
            user_email="hybrid@example.com",
            effective_data_scopes=[DATA_SCOPE_SUPERVISED, DATA_SCOPE_PROJECT],
            supervised_task_ids=[task_id],
            supervised_out_task_ids=["OUT-1"],
            project_ids=[project_id],
        )

        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            "task",
            context,
        )

        self.assertEqual(
            scope_filter,
            {
                "$and": [
                    {"tenant_id": tenant_id},
                    {
                        "$or": [
                            {
                                "$or": [
                                    {"_id": {"$in": [task_id]}},
                                    {"out_task_id": {"$in": ["OUT-1"]}},
                                ]
                            },
                            {"project_id": {"$in": [project_id]}},
                        ]
                    },
                ]
            },
        )

    async def test_build_resource_scope_filter_returns_empty_when_sub_scopes_are_empty(self):
        tenant_id = PydanticObjectId()
        context = ScopeContext(
            tenant_id=tenant_id,
            user_id=PydanticObjectId(),
            user_email="owner@example.com",
            effective_data_scopes=[
                DATA_SCOPE_TEAM,
                DATA_SCOPE_SUPERVISED,
                DATA_SCOPE_PROJECT,
            ],
        )

        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            "data",
            context,
        )

        self.assertEqual(
            scope_filter,
            {
                "$and": [
                    {"tenant_id": tenant_id},
                    {"_id": {"$in": []}},
                ]
            },
        )

    async def test_project_supervised_and_project_scopes_are_unioned(self):
        tenant_id = PydanticObjectId()
        supervised_project_id = PydanticObjectId()
        owned_project_id = PydanticObjectId()
        context = ScopeContext(
            tenant_id=tenant_id,
            user_id=PydanticObjectId(),
            user_email="hybrid@example.com",
            effective_data_scopes=[DATA_SCOPE_SUPERVISED, DATA_SCOPE_PROJECT],
            supervised_project_ids=[supervised_project_id],
            project_ids=[owned_project_id],
        )

        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            "project",
            context,
        )

        self.assertEqual(
            scope_filter,
            {
                "$and": [
                    {"tenant_id": tenant_id},
                    {
                        "$or": [
                            {"_id": {"$in": [supervised_project_id]}},
                            {"_id": {"$in": [owned_project_id]}},
                        ]
                    },
                ]
            },
        )

    async def test_subtask_project_scope_uses_project_task_ids(self):
        tenant_id = PydanticObjectId()
        project_task_id = PydanticObjectId()
        context = ScopeContext(
            tenant_id=tenant_id,
            user_id=PydanticObjectId(),
            user_email="owner@example.com",
            effective_data_scopes=[DATA_SCOPE_PROJECT],
            project_ids=[PydanticObjectId()],
            project_task_ids=[project_task_id],
        )

        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            "subtask",
            context,
        )

        self.assertEqual(
            scope_filter,
            {
                "$and": [
                    {"tenant_id": tenant_id},
                    {"task_id": {"$in": [project_task_id]}},
                ]
            },
        )

    async def test_tenant_scope_short_circuits_task_resource(self):
        tenant_id = PydanticObjectId()
        context = ScopeContext(
            tenant_id=tenant_id,
            user_id=PydanticObjectId(),
            user_email="manager@example.com",
            effective_data_scopes=[DATA_SCOPE_TENANT],
        )

        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            "task",
            context,
        )

        self.assertEqual(
            scope_filter,
            {"tenant_id": tenant_id},
        )

    async def test_project_supervised_scope_uses_supervised_project_ids(self):
        tenant_id = PydanticObjectId()
        project_id = PydanticObjectId()
        context = ScopeContext(
            tenant_id=tenant_id,
            user_id=PydanticObjectId(),
            user_email="owner@example.com",
            effective_data_scopes=[DATA_SCOPE_SUPERVISED],
            supervised_project_ids=[project_id],
        )

        scope_filter = DataScopeService.build_resource_scope_filter_from_context(
            "project",
            context,
        )

        self.assertEqual(
            scope_filter,
            {
                "$and": [
                    {"tenant_id": tenant_id},
                    {"_id": {"$in": [project_id]}},
                ]
            },
        )

    async def test_no_tenant_user_project_scope_uses_target_tenant(self):
        tenant_id = PydanticObjectId()
        project_id = PydanticObjectId()
        project_task_id = PydanticObjectId()
        current_user = SimpleNamespace(
            id=PydanticObjectId(),
            tenant_id=None,
            email="owner@example.com",
            is_superuser=False,
            roles=["supervisor"],
        )
        roles = [
            SimpleNamespace(code="supervisor", data_scope=DATA_SCOPE_PROJECT),
        ]
        project_docs = [{"_id": project_id}]
        project_task_docs = [{"_id": project_task_id, "out_task_id": "OUT-1"}]

        with (
            patch("app.services.data_scope_service.Role.find") as mock_role_find,
            patch("app.services.data_scope_service.Project.aggregate") as mock_project_aggregate,
            patch("app.services.data_scope_service.Task.aggregate") as mock_task_aggregate,
        ):
            mock_role_find.return_value = AsyncListResult(roles)
            mock_project_aggregate.return_value = AsyncListResult(project_docs)
            mock_task_aggregate.return_value = AsyncListResult(project_task_docs)

            scope_filter = await DataScopeService.build_compatible_resource_scope_filter(
                "data",
                current_user,
                tenant_id,
            )

        self.assertEqual(
            mock_project_aggregate.call_args.args[0][0]["$match"],
            {
                "status": {"$ne": "DELETE"},
                "$or": [
                    {"production_owner": "owner@example.com"},
                    {"delivery_owner": "owner@example.com"},
                ],
                "tenant_id": tenant_id,
            },
        )
        self.assertEqual(
            scope_filter,
            {
                "$and": [
                    {"tenant_id": tenant_id},
                    {"project_id": {"$in": [project_id]}},
                ]
            },
        )

    async def test_no_tenant_user_project_scope_without_target_tenant_uses_role_scope(self):
        project_id = PydanticObjectId()
        current_user = SimpleNamespace(
            id=PydanticObjectId(),
            tenant_id=None,
            email="owner@example.com",
            is_superuser=False,
            roles=["supervisor"],
        )
        roles = [
            SimpleNamespace(code="supervisor", data_scope=DATA_SCOPE_PROJECT),
        ]
        project_docs = [{"_id": project_id}]

        with (
            patch("app.services.data_scope_service.Role.find") as mock_role_find,
            patch("app.services.data_scope_service.Project.aggregate") as mock_project_aggregate,
            patch("app.services.data_scope_service.Task.aggregate") as mock_task_aggregate,
        ):
            mock_role_find.return_value = AsyncListResult(roles)
            mock_project_aggregate.return_value = AsyncListResult(project_docs)
            mock_task_aggregate.return_value = AsyncListResult([])

            scope_filter = await DataScopeService.build_compatible_resource_scope_filter(
                "data",
                current_user,
            )

        self.assertNotIn(
            "tenant_id",
            mock_project_aggregate.call_args.args[0][0]["$match"],
        )
        self.assertEqual(scope_filter, {"project_id": {"$in": [project_id]}})

    async def test_no_tenant_user_tenant_scope_requires_target_tenant(self):
        current_user = SimpleNamespace(
            id=PydanticObjectId(),
            tenant_id=None,
            email="manager@example.com",
            is_superuser=False,
            roles=["manager"],
        )
        roles = [
            SimpleNamespace(code="manager", data_scope=DATA_SCOPE_TENANT),
        ]

        with patch("app.services.data_scope_service.Role.find") as mock_role_find:
            mock_role_find.return_value = AsyncListResult(roles)
            scope_filter = await DataScopeService.build_compatible_resource_scope_filter(
                "data",
                current_user,
            )

        self.assertEqual(scope_filter, DataScopeService.empty_filter())

    async def test_no_tenant_user_tenant_scope_uses_target_tenant(self):
        tenant_id = PydanticObjectId()
        current_user = SimpleNamespace(
            id=PydanticObjectId(),
            tenant_id=None,
            email="manager@example.com",
            is_superuser=False,
            roles=["manager"],
        )
        roles = [
            SimpleNamespace(code="manager", data_scope=DATA_SCOPE_TENANT),
        ]

        with patch("app.services.data_scope_service.Role.find") as mock_role_find:
            mock_role_find.return_value = AsyncListResult(roles)
            scope_filter = await DataScopeService.build_compatible_resource_scope_filter(
                "data",
                current_user,
                tenant_id,
            )

        self.assertEqual(scope_filter, {"tenant_id": tenant_id})

    async def test_user_with_tenant_scope_ignores_target_tenant_and_keeps_user_tenant(self):
        user_tenant_id = PydanticObjectId()
        target_tenant_id = PydanticObjectId()
        current_user = SimpleNamespace(
            id=PydanticObjectId(),
            tenant_id=user_tenant_id,
            email="manager@example.com",
            is_superuser=False,
            roles=["manager"],
        )
        roles = [
            SimpleNamespace(code="manager", data_scope=DATA_SCOPE_TENANT),
        ]

        with patch("app.services.data_scope_service.Role.find") as mock_role_find:
            mock_role_find.return_value = AsyncListResult(roles)
            scope_filter = await DataScopeService.build_compatible_resource_scope_filter(
                "data",
                current_user,
                target_tenant_id,
            )

        self.assertEqual(scope_filter, {"tenant_id": user_tenant_id})

    async def test_is_tenant_only_scope_filter(self):
        tenant_id = PydanticObjectId()

        self.assertTrue(DataScopeService.is_tenant_only_scope_filter({}, tenant_id))
        self.assertTrue(
            DataScopeService.is_tenant_only_scope_filter(
                {"tenant_id": tenant_id},
                tenant_id,
            )
        )
        self.assertFalse(
            DataScopeService.is_tenant_only_scope_filter(
                {"$and": [{"tenant_id": tenant_id}, {"user": "a@example.com"}]},
                tenant_id,
            )
        )


if __name__ == "__main__":
    unittest.main()
