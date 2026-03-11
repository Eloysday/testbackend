import requests
import json
import pandas as pd
import time

# BASE_URL = "http://115.190.51.6:8001/api/v1"
# BASE_URL = "http://192.168.1.106:8001/api/v1"
BASE_URL = "http://127.0.0.1:8001/api/v1"
LOGIN_URL = f"{BASE_URL}/auth/login"
insert_data_url = f"{BASE_URL}/admin/user/"

LOGIN_DATA = {"username": "manager@lumosbot.tech", "password": "lumos123"}


def login():
    """登录并获取访问令牌"""
    print("正在登录...")
    try:
        response = requests.post(LOGIN_URL, data=LOGIN_DATA)
        response.raise_for_status()  # 如果状态码不是 2xx，抛出异常

        data = response.json()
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


def insert_user(c, token, data):
    print(f"\n{c}导入数据{data}")
    response = make_authenticated_request(
        insert_data_url, method="POST", json_data=data, token=token
    )
    if response:
        try:
            response.json()
            print("  -> 成功")
            return True
        except json.JSONDecodeError:
            print(f"  -> 失败: 服务器返回非 JSON 格式内容 - {response.text}")
            return False
    else:
        print("  -> 失败")
        return False


def read_excel(token, file_path):
    try:
        df = pd.read_excel(
            file_path,
            header=None,  # 第1行作为列名（若不需要列名，设为 None）
            dtype=str,  # 统一转为字符串，避免数据类型自动转换问题
            na_filter=False,  # 空值保留为空字符串，不转 NaN
            engine="openpyxl",  # 读取.xlsx用openpyxl，.xls用xlrd（需额外安装）
        )
    except ImportError:
        print("缺少Excel读取依赖，请执行：pip install openpyxl xlrd")
        return
    except Exception as e:
        print(f"读取Excel文件失败: {e}")
        return

    total_count = 0  # 总处理条数
    success_count = 0  # 成功插入条数

    # 遍历每行数据（转为字典格式）
    for row in df.to_dict(orient="records"):
        total_count += 1
        time.sleep(0.01)  # 轻微延迟，避免请求过快

        try:
            insert_data_dict = {
                "email": row[0],
                "nickname": row[1],
                "password": row[2],
                "roles": ["collector"],
            }
            # print(insert_data_dict)
            # 4. 调用插入函数
            insert_result = insert_user(total_count, token, insert_data_dict)
            if insert_result:
                success_count += 1

        except Exception as e:
            print(f"第{total_count}行：解析/插入出错 - {e}")

    # 输出最终统计
    print("\n处理完成！")
    print(
        f"总条数: {total_count}, 成功导入: {success_count}, 失败条数: {total_count - success_count}"
    )


def main():
    """主函数"""
    token = login()
    if not token:
        print("登录失败，无法继续执行初始化操作。")
        return
    file_path = "/Users/chen/Downloads/采集员账号导入.xlsx"
    read_excel(token, file_path)
    print("\n导入完成。")


if __name__ == "__main__":
    main()
