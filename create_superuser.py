import requests


def create_user():
    url = "http://localhost:8001/api/v1/auth/register"

    payload = {
        "email": "lumos@lumosbot.tech",
        "password": "lumos123lumos",
        "nickname": "超管",
    }

    headers = {"Content-Type": "application/json"}

    try:
        response = requests.post(url, json=payload, headers=headers)
        if response.status_code == 200 or response.status_code == 201:
            print("用户创建成功！")
            try:
                response_data = response.json()
                print(f"响应内容: {response_data}")
            except requests.exceptions.JSONDecodeError:
                print(f"响应内容 (非JSON): {response.text}")
        else:
            print(f"请求失败。状态码: {response.status_code}")
            print(f"错误信息: {response.text}")

    except requests.exceptions.ConnectionError:
        print("连接错误：无法连接到服务器。请检查 URL 和网络。")
    except requests.exceptions.Timeout:
        print("请求超时：服务器响应时间过长。")
    except requests.exceptions.RequestException as e:
        print(f"发生了一个请求相关的错误: {e}")


if __name__ == "__main__":
    create_user()
