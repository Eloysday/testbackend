import requests
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.data_scope import (  # noqa: E402
    get_default_data_scope_weight,
    get_seed_data_scope_for_role,
)

# BASE_URL = "http://192.168.1.106:8001/api/v1"
BASE_URL = "http://127.0.0.1:8001/api/v1"
# BASE_URL = "https://dataplatform.lumosbot.tech/api/v1"
# BASE_URL = "https://dataplatform-qa.lumosbot.tech/api/v1"
LOGIN_URL = f"{BASE_URL}/auth/login"
PERMISSION_URL = f"{BASE_URL}/permission/"
ROLE_URL = f"{BASE_URL}/role/"
SCENE_URL = f"{BASE_URL}/scene/"

LOGIN_DATA = {"username": "lumos@lumosbot.tech", "password": "lumos123"}

# 要创建的权限列表
PERMISSIONS_LIST = [
    {"code": "role:list", "name": "角色列表", "description": "角色列表"},
    {"code": "project:add", "name": "创建项目", "description": "创建项目"},
    {"code": "project:list", "name": "项目列表", "description": "项目列表"},
    {"code": "project:read", "name": "项目详情", "description": "项目详情"},
    {"code": "project:update", "name": "项目修改", "description": "项目修改"},
    {"code": "project:delete", "name": "删除项目", "description": "删除项目"},
    {"code": "user:add", "name": "创建用户", "description": "创建用户"},
    {
        "code": "user:reset_password",
        "name": "重置用户密码",
        "description": "重置用户密码",
    },
    {
        "code": "user:assign_roles",
        "name": "给用户分配角色",
        "description": "给用户分配角色",
    },
    {"code": "user:update", "name": "修改用户信息", "description": "修改用户信息"},
    {"code": "user:list", "name": "用户列表", "description": "用户列表"},
    {"code": "audit_log:list", "name": "操作日志列表", "description": "操作日志列表"},
    {"code": "workstation:add", "name": "创建工位", "description": "创建工位"},
    {"code": "workstation:list", "name": "工位列表", "description": "工位列表"},
    {"code": "workstation:read", "name": "工位详情", "description": "工位详情"},
    {"code": "workstation:update", "name": "修改工位", "description": "修改工位"},
    {"code": "workstation:delete", "name": "删除工位", "description": "删除工位"},
    {"code": "task:add", "name": "创建任务", "description": "创建任务"},
    {"code": "task:list", "name": "任务列表", "description": "任务列表"},
    {"code": "task:read", "name": "任务详情", "description": "任务详情"},
    {"code": "task:update", "name": "任务更新", "description": "更新任务"},
    {"code": "task:status", "name": "任务开关", "description": "开启/关闭任务"},
    {"code": "task:delete", "name": "删除任务", "description": "删除任务"},
    {"code": "task:dispatch", "name": "指派督导员", "description": "指派督导员"},
    {"code": "task_gt:add", "name": "创建任务GT", "description": "创建任务GT快照"},
    {"code": "task_gt:list", "name": "任务GT列表", "description": "查询任务GT列表"},
    {"code": "task_gt:read", "name": "任务GT详情", "description": "查看任务GT详情"},
    {"code": "task_gt:set", "name": "设置任务GT", "description": "设置任务当前生效GT"},
    {"code": "subtask:add", "name": "创建排期", "description": "创建排期"},
    {"code": "subtask:list", "name": "排期列表", "description": "排期列表"},
    {"code": "subtask:read", "name": "排期详情", "description": "排期详情"},
    {"code": "subtask:update", "name": "排期更新", "description": "更新排期"},
    {"code": "subtask:delete", "name": "删除排期", "description": "删除排期"},
    {"code": "data:add", "name": "上传数据", "description": "上传数据"},
    {"code": "data:list", "name": "数据列表", "description": "数据列表"},
    {"code": "data:read", "name": "数据详情", "description": "数据数据详情"},
    {"code": "data:delete", "name": "删除数据", "description": "删除数据"},
    {"code": "statistics:total", "name": "数据总量统计", "description": "数据总量统计"},
    {
        "code": "statistics:daily_total",
        "name": "按天数据总量统计",
        "description": "按天数据总量统计",
    },
    {"code": "scene:add", "name": "创建场景", "description": "创建场景"},
    {"code": "scene:list", "name": "场景列表", "description": "场景列表"},
    {"code": "scene:read", "name": "场景详情", "description": "场景详情"},
    {"code": "scene:update", "name": "修改场景", "description": "修改场景"},
    {"code": "scene:delete", "name": "删除场景", "description": "删除场景"},
    {"code": "company:add", "name": "创建外包公司", "description": "创建外包公司"},
    {"code": "company:list", "name": "外包公司列表", "description": "外包公司列表"},
    {"code": "company:read", "name": "外包公司详情", "description": "外包公司详情"},
    {"code": "company:update", "name": "修改外包公司", "description": "修改外包公司"},
    {"code": "company:delete", "name": "删除外包公司", "description": "删除外包公司"},
    {"code": "tenant:add", "name": "创建组织", "description": "创建组织"},
    {"code": "tenant:list", "name": "组织列表", "description": "组织列表"},
    {"code": "tenant:menu", "name": "组织菜单", "description": "组织菜单"},
    {"code": "tenant:read", "name": "组织详情", "description": "组织详情"},
    {"code": "tenant:update", "name": "组织修改", "description": "组织修改"},
    {"code": "tenant:delete", "name": "删除组织", "description": "删除组织"},
    {"code": "delivery:add", "name": "创建交付单", "description": "创建交付单"},
    {"code": "delivery:list", "name": "交付单列表", "description": "交付单列表"},
    {"code": "delivery:read", "name": "交付单详情", "description": "交付单详情"},
    {"code": "delivery:update", "name": "修改交付单", "description": "交付单修改"},
    {"code": "delivery:delete", "name": "删除交付单", "description": "删除交付单"},
    {"code": "delivery:exec", "name": "执行交付单", "description": "执行交付单"},
    {"code": "delivery:preview", "name": "预览交付单", "description": "预览交付单"},
    {"code": "tos-config:add", "name": "创建TOS配置", "description": "创建TOS配置"},
    {"code": "tos-config:list", "name": "TOS配置列表", "description": "TOS配置列表"},
    {"code": "tos-config:read", "name": "TOS配置详情", "description": "TOS配置详情"},
    {"code": "tos-config:update", "name": "修改TOS配置", "description": "修改TOS配置"},
    {"code": "order:list", "name": "订单列表", "description": "订单列表"},
    {"code": "order:read", "name": "订单详情", "description": "订单详情"},
    {"code": "order:update", "name": "修改订单", "description": "修改订单"},
    {"code": "product:add", "name": "商品创建", "description": "商品创建"},
    {"code": "product:list", "name": "商品列表", "description": "商品列表"},
    {"code": "product:read", "name": "商品详情", "description": "商品详情"},
    {"code": "product:update", "name": "修改商品", "description": "修改商品"},
    {"code": "team:add", "name": "创建小组", "description": "创建小组"},
    {"code": "team:list", "name": "小组列表", "description": "小组列表"},
    {"code": "team:read", "name": "小组详情", "description": "小组详情"},
    {"code": "team:update", "name": "修改小组", "description": "修改小组"},
    {"code": "team:delete", "name": "删除小组", "description": "删除小组"},
    {"code": "ticket:add", "name": "创建工单", "description": "创建工单"},
    {"code": "ticket:list", "name": "工单列表", "description": "查看所有工单列表"},
    {"code": "ticket:read", "name": "工单详情", "description": "查看工单详情"},
    {"code": "ticket:assign", "name": "分配工单", "description": "分配工单给督导员"},
    {
        "code": "ticket:process",
        "name": "处理工单",
        "description": "接受、完成、退回工单",
    },
    {"code": "ticket:cancel", "name": "取消工单", "description": "取消工单"},
    {
        "code": "ticket:statistics",
        "name": "统计接口访问权限",
        "description": "统计接口访问权限",
    },
    {"code": "diagnostic:add", "name": "创建诊断条目", "description": "创建诊断库条目"},
    {"code": "diagnostic:list", "name": "诊断库列表", "description": "诊断库列表"},
    {"code": "diagnostic:read", "name": "诊断详情", "description": "诊断条目详情"},
    {
        "code": "diagnostic:update",
        "name": "修改诊断条目",
        "description": "修改诊断库条目",
    },
    {"code": "diagnostic:delete",
        "name": "删除诊断条目",
        "description": "删除诊断库条目",
    },
    # ==================== 设备管理相关权限 ====================
    {"code": "accessory:add", "name": "创建配件", "description": "创建配件"},
    {"code": "accessory:list", "name": "配件列表", "description": "配件列表"},
    {"code": "accessory:read", "name": "配件详情", "description": "配件详情"},
    {"code": "accessory:update", "name": "修改配件", "description": "修改配件"},
    {"code": "accessory:delete", "name": "删除配件", "description": "删除配件"},
    {"code": "device_model:add", "name": "创建设备型号", "description": "创建设备型号"},
    {"code": "device_model:list", "name": "设备型号列表", "description": "设备型号列表"},
    {"code": "device_model:read", "name": "设备型号详情", "description": "设备型号详情"},
    {"code": "device_model:update", "name": "修改设备型号", "description": "修改设备型号"},
    {"code": "device_model:delete", "name": "删除设备型号", "description": "删除设备型号"},
    {"code": "device:add", "name": "创建设备", "description": "创建设备"},
    {"code": "device:list", "name": "设备列表", "description": "设备列表"},
    {"code": "device:read", "name": "设备详情", "description": "设备详情"},
    {"code": "device:update", "name": "修改设备", "description": "修改设备"},
    {"code": "device:delete", "name": "删除设备", "description": "删除设备"},
    {"code": "device:stats", "name": "设备统计", "description": "设备统计"},
]

FILTER_PERMISSIONS_LIST = [
    {"code": "role:filter", "name": "角色筛选", "description": "角色轻量筛选"},
    {"code": "permission:filter", "name": "权限筛选", "description": "权限轻量筛选"},
    {"code": "project:filter", "name": "项目筛选", "description": "项目轻量筛选"},
    {"code": "user:filter", "name": "用户筛选", "description": "用户轻量筛选"},
    {"code": "workstation:filter", "name": "工位筛选", "description": "工位轻量筛选"},
    {"code": "task:filter", "name": "任务筛选", "description": "任务轻量筛选"},
    {"code": "subtask:filter", "name": "排期筛选", "description": "排期轻量筛选"},
    {"code": "scene:filter", "name": "场景筛选", "description": "场景轻量筛选"},
    {
        "code": "company:filter",
        "name": "外包公司筛选",
        "description": "外包公司轻量筛选",
    },
    {"code": "tenant:filter", "name": "组织筛选", "description": "组织轻量筛选"},
    {
        "code": "tos-config:filter",
        "name": "上传配置筛选",
        "description": "上传配置轻量筛选",
    },
    {"code": "team:filter", "name": "小组筛选", "description": "小组轻量筛选"},
    {"code": "tag:filter", "name": "标签筛选", "description": "标签轻量筛选"},
]

PERMISSIONS_LIST.extend(FILTER_PERMISSIONS_LIST)

# 要创建的角色列表
ROLES_LIST = [
    {
        "code": "manager_read",
        "name": "管理者(只读)",
        "description": "管理者(只读)",
        "permissions": [
            "project:list",
            "project:read",
            "user:list",
            "audit_log:list",
            "workstation:list",
            "workstation:read",
            "task:list",
            "task:read",
            "task_gt:list",
            "task_gt:read",
            "subtask:list",
            "subtask:read",
            "data:list",
            "data:read",
            "statistics:total",
            "statistics:daily_total",
            "role:list",
            "scene:list",
            "scene:read",
            "company:list",
            "company:read",
            "delivery:list",
            "delivery:read",
            "tos-config:read",
            "ticket:list",
            "ticket:read",
            "ticket:statistics",
            "diagnostic:list",
            "diagnostic:read",
        ],
    },
    {
        "code": "delivery_manager",
        "name": "交付员",
        "description": "交付员",
        "permissions": [
            "project:list",
            "project:read",
            "user:list",
            "workstation:list",
            "workstation:read",
            "task:list",
            "task:read",
            "task_gt:list",
            "task_gt:read",
            "subtask:list",
            "subtask:read",
            "data:list",
            "data:read",
            "statistics:total",
            "statistics:daily_total",
            "role:list",
            "scene:list",
            "scene:read",
            "company:list",
            "company:read",
            "tenant:list",
            "tenant:read",
            "delivery:add",
            "delivery:list",
            "delivery:update",
            "delivery:read",
            "delivery:exec",
            "delivery:preview",
            "tos-config:read",
            "order:list",
            "order:read",
            "order:update",
            "product:list",
            "product:read",
            "product:update",
        ],
    },
    {
        "code": "delivery_supervisor",
        "name": "交付主管",
        "description": "交付主管",
        "permissions": [
            "project:add",
            "project:list",
            "project:read",
            "project:update",
            "task:add",
            "task:list",
            "task:read",
            "task:update",
            "task:status",
            "task:dispatch",
            "task_gt:add",
            "task_gt:list",
            "task_gt:read",
            "task_gt:set",
            "subtask:add",
            "subtask:list",
            "subtask:read",
            "subtask:update",
            "data:add",
            "data:list",
            "data:read",
            "scene:add",
            "scene:list",
            "scene:read",
            "scene:update",
            "tos-config:add",
            "tos-config:list",
            "tos-config:read",
            "tos-config:update",
            "ticket:add",
            "ticket:list",
            "ticket:read",
            "ticket:assign",
            "ticket:cancel",
            "ticket:process",
            "ticket:statistics",
            "diagnostic:add",
            "diagnostic:read",
            "diagnostic:list",
            "diagnostic:update",
            "team:add",
            "team:list",
            "team:read",
            "team:update",
        ],
    },
    {
        "code": "manager",
        "name": "管理员",
        "description": "数采管理员",
        "permissions": [
            "project:add",
            "project:list",
            "project:read",
            "project:update",
            "user:add",
            "user:reset_password",
            "user:assign_roles",
            "user:update",
            "user:list",
            "audit_log:list",
            "workstation:add",
            "workstation:update",
            "workstation:list",
            "workstation:read",
            "task:add",
            "task:list",
            "task:read",
            "task:update",
            "task:status",
            "task:delete",
            "task_gt:add",
            "task_gt:list",
            "task_gt:read",
            "task_gt:set",
            "subtask:add",
            "subtask:list",
            "subtask:read",
            "subtask:update",
            "subtask:delete",
            "data:add",
            "data:list",
            "data:read",
            "data:delete",
            "statistics:total",
            "statistics:daily_total",
            "role:list",
            "scene:add",
            "scene:list",
            "scene:read",
            "scene:update",
            "company:add",
            "company:list",
            "company:read",
            "company:update",
            "tenant:menu",
            "delivery:add",
            "delivery:list",
            "delivery:update",
            "delivery:read",
            "delivery:exec",
            "delivery:preview",
            "team:add",
            "team:list",
            "team:read",
            "team:update",
            "team:delete",
            "tos-config:add",
            "tos-config:read",
            "tos-config:update",
            "ticket:add",
            "ticket:list",
            "ticket:read",
            "ticket:assign",
            "ticket:process",
            "ticket:cancel",
            "ticket:statistics",
            "diagnostic:add",
            "diagnostic:list",
            "diagnostic:read",
            "diagnostic:update",
        ],
    },
    {
        "code": "collector",
        "name": "数采员",
        "description": "数采员",
        "permissions": [
            "subtask:read",
            "data:add",
            "workstation:list",
            "ticket:add",
            "ticket:read",
            "ticket:process",
            "ticket:cancel",
            "diagnostic:list",
            "diagnostic:read",
        ],
    },
    {
        "code": "team_leader",
        "name": "督导员",
        "description": "小组督导员，可查看本组数据",
        "permissions": [
            "role:list",
            "project:list",
            "project:read",
            "user:list",
            "workstation:list",
            "workstation:read",
            "task:list",
            "task:read",
            "task_gt:list",
            "task_gt:read",
            "subtask:list",
            "subtask:read",
            "subtask:add",
            "subtask:update",
            "data:list",
            "data:read",
            "statistics:total",
            "statistics:daily_total",
            "team:read",
            "scene:list",
            "scene:read",
            "company:list",
            "ticket:add",
            "ticket:list",
            "ticket:read",
            "ticket:assign",
            "ticket:process",
            "ticket:cancel",
            "ticket:statistics",
            "diagnostic:list",
            "diagnostic:read",
        ],
    },
    {
        "code": "group_leader",
        "name": "组长",
        "description": "组长",
        "permissions": [
            "ticket:add",
            "ticket:list",
            "ticket:read",
            "ticket:process",
            "ticket:cancel",
            "diagnostic:list",
            "diagnostic:read",
        ],
    },
    {
        "code": "supervisor",
        "name": "生产主管",
        "description": "生产主管",
        "permissions": [
            "project:add",
            "project:list",
            "project:read",
            "project:update",
            "role:list",
            "project:list",
            "project:read",
            "user:list",
            "workstation:list",
            "workstation:read",
            "task:add",
            "task:list",
            "task:read",
            "task:update",
            "task:status",
            "task:dispatch",
            "task_gt:add",
            "task_gt:list",
            "task_gt:read",
            "task_gt:set",
            "subtask:list",
            "subtask:read",
            "subtask:add",
            "subtask:update",
            "data:list",
            "data:read",
            "statistics:total",
            "statistics:daily_total",
            "team:read",
            "team:add",
            "team:list",
            "team:update",
            "scene:list",
            "scene:read",
            "company:list",
            "ticket:add",
            "ticket:list",
            "ticket:read",
            "ticket:assign",
            "ticket:process",
            "ticket:cancel",
            "ticket:statistics",
            "diagnostic:add",
            "diagnostic:list",
            "diagnostic:read",
            "diagnostic:update",
        ],
    },
]

FILTER_PERMISSION_CODES = {item["code"] for item in FILTER_PERMISSIONS_LIST}
FILTER_PERMISSION_MODULES = {code.rsplit(":", 1)[0] for code in FILTER_PERMISSION_CODES}

for role in ROLES_LIST:
    role_permissions = role.get("permissions", [])
    role_permission_modules = {
        permission.rsplit(":", 1)[0]
        for permission in role_permissions
        if ":" in permission
    }
    for module in sorted(FILTER_PERMISSION_MODULES & role_permission_modules):
        filter_permission = f"{module}:filter"
        if filter_permission not in role_permissions:
            role_permissions.append(filter_permission)


def apply_role_data_scope_defaults(role_list):
    for role in role_list:
        data_scope = get_seed_data_scope_for_role(role.get("code"))
        role["data_scope"] = data_scope
        role["data_scope_weight"] = get_default_data_scope_weight(data_scope)


apply_role_data_scope_defaults(ROLES_LIST)

SCENE_LIST = [
    {"code": "O", "name": "办公室场景"},
    {"code": "H", "name": "家政场景"},
    {"code": "L", "name": "实验室场景"},
    {"code": "F", "name": "工业场景"},
    {"code": "K", "name": "厨房"},
]


def login():
    """登录并获取访问令牌"""
    print("正在登录...")
    try:
        response = requests.post(LOGIN_URL, data=LOGIN_DATA)
        response.raise_for_status()  # 如果状态码不是 2xx，抛出异常

        data = response.json()
        print(f"{data}")
        access_token = data.get("data", {}).get("accessToken")

        if not access_token:
            raise ValueError("登录响应中未找到 accessToken")

        print("登录成功！")
        return access_token

    except requests.exceptions.HTTPError as http_err:
        print(f"HTTP 错误: {http_err}")
        print(f"响应内容: {response.text}")
        return None
    except requests.exceptions.RequestException as req_err:
        print(f"请求错误: {req_err}")
        return None
    except ValueError as val_err:
        print(f"数据解析错误: {val_err}")
        return None


def make_authenticated_request(url, method="GET", json_data=None, token=None):
    """使用 Bearer Token 发起认证请求"""
    if not token:
        print("错误：缺少认证令牌。")
        return None

    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    try:
        if method.upper() == "POST":
            response = requests.post(url, headers=headers, json=json_data)
        elif method.upper() == "GET":
            response = requests.get(url, headers=headers)
        # 可以根据需要添加 PUT, DELETE 等
        else:
            print(f"不支持的请求方法: {method}")
            return None

        response.raise_for_status()
        return response

    except requests.exceptions.HTTPError as http_err:
        print(f"HTTP 错误: {http_err}")
        print(f"响应内容: {response.text}")
        return None
    except requests.exceptions.RequestException as req_err:
        print(f"请求错误: {req_err}")
        return None


def create_permissions(token):
    """创建权限"""
    print("\n开始创建权限...")
    for perm_data in PERMISSIONS_LIST:
        print(f"正在创建权限: {perm_data['name']} (Code: {perm_data['code']})")
        response = make_authenticated_request(
            PERMISSION_URL, method="POST", json_data=perm_data, token=token
        )
        if response:
            try:
                resp_json = response.json()
                print(f"  -> 成功: {resp_json}")
            except json.JSONDecodeError:
                print(f"  -> 成功: 服务器返回非 JSON 格式内容 - {response.text}")
        else:
            print(f"  -> 失败: 无法创建权限 {perm_data['name']}")


def create_roles(token):
    """创建角色"""
    print("\n开始创建角色...")
    for role_data in ROLES_LIST:
        print(f"正在创建角色: {role_data['name']}")
        response = make_authenticated_request(
            ROLE_URL, method="POST", json_data=role_data, token=token
        )
        if response:
            try:
                resp_json = response.json()
                print(f"  -> 成功: {resp_json}")
            except json.JSONDecodeError:
                print(f"  -> 成功: 服务器返回非 JSON 格式内容 - {response.text}")
        else:
            print(f"  -> 失败: 无法创建角色 {role_data['name']}")


def create_scenes(token):
    """创建场景"""
    print("\n开始创建场景...")
    for scene_data in SCENE_LIST:
        print(f"正在创建场景: {scene_data['code']} {scene_data['name']}")
        response = make_authenticated_request(
            SCENE_URL, method="POST", json_data=scene_data, token=token
        )
        if response:
            try:
                resp_json = response.json()
                print(f"  -> 成功: {resp_json}")
            except json.JSONDecodeError:
                print(f"  -> 成功: 服务器返回非 JSON 格式内容 - {response.text}")
        else:
            print(f"  -> 失败: 无法创建场景 {scene_data['name']}")


def main():
    """主函数"""
    token = login()
    if not token:
        print("登录失败，无法继续执行初始化操作。")
        return

    # 使用获取到的 token 创建权限和角色
    create_permissions(token)
    create_roles(token)

    print("\n初始化完成。")


if __name__ == "__main__":
    main()
