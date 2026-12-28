"""从仓库根目录运行 python -m example。"""

from example import add_get, errors, messages, scopes, search


def main():
    for demo in (add_get, messages, scopes, search, errors):
        print(f"\n=== {demo.__doc__} ===")
        demo.main()


if __name__ == "__main__":
    main()
