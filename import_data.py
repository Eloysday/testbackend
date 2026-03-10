import requests
import json
import pandas as pd
import time
from datetime import datetime, timezone

BASE_URL = "http://192.168.1.106:8001/api/v1"
# BASE_URL = "http://127.0.0.1:8001/api/v1"
LOGIN_URL = f"{BASE_URL}/auth/login"
insert_data_url = f"{BASE_URL}/data/insert"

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


def insert_data(c, token, data):
    print(f"\n{c}导入数据{data['session_path']}")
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


def read_csv(token, file_path):
    df = pd.read_csv(
        file_path,
        header=0,  # 第1行作为列名（若不需要列名，设为 None）
        dtype=str,  # 统一转为字符串，避免数据类型自动转换问题
        encoding="utf-8",  # 解决中文乱码
        sep=",",  # 按实际分隔符调整
        na_filter=False,  # 空值保留为空字符串，不转 NaN
        skip_blank_lines=True,  # 跳过空行
    )
    c = 0
    sc = 0
    for row in df.to_dict(orient="records"):
        c = c + 1
        time.sleep(0.01)
        try:
            datestr = row["source_dir"].split("/")[5]
            dt = datetime.strptime(datestr, "%Y%m%d").replace(tzinfo=timezone.utc)
            iso_string = dt.isoformat()
            d = {
                "created_at": iso_string,
                "scene_type": row["task_id"][8],
                "out_task_id": row["task_id"],
                "bg": row["session_path"].split("/")[1],
                "session_path": "all_raw_data/" + datestr + "/" + row["session_path"],
                "evaluate_status": row["summary"].upper(),
                "urdf_acone": row["urdf_acone"].upper(),
                "urdf_realman": row["urdf_realman"].upper(),
                "urdf_galaxea": row["urdf_galaxea"].upper(),
            }
            r = insert_data(c, token, d)
            if r:
                sc += 1
        except Exception as e:
            print(f"解析出错：{e}")

    print(f"总条数: {c}, 成功导入: {sc}")


def main():
    """主函数"""
    token = login()
    if not token:
        print("登录失败，无法继续执行初始化操作。")
        return
    file_path = "all_raw_records.csv"
    read_csv(token, file_path)
    print("\n导入完成。")


if __name__ == "__main__":
    main()
