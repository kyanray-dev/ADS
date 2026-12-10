# 有点东西 · 线上版

浏览器扩展在支持的 AI 对话页推荐有点东西商城的商品，提供文字链和商品卡片。文字链使用本轮提问、AI 回复和商品规格生成推荐语，卡片显示对应商品主图。广告链接跳到独立商品页并记录来源。

[官方安装页](https://ad.kyan.uno/extension/) · [GitHub 安装包](https://github.com/kyanray-dev/ADS/raw/refs/heads/main/plugin-server/downloads/plugin.zip) · [商城](https://shop.kyan.uno/) · [本地版仓库](https://github.com/kyanray-dev/ADS-LOCAL)

## 安装与构建

当前版本为 **1.7.0**，连接 `https://ad.kyan.uno`。解压安装包后，在 Chrome 或 Edge 的扩展管理页打开开发者模式，选择「加载已解压的扩展程序」。也可以直接加载仓库的 `plugin/` 目录。

修改前端后，从仓库根目录重新构建线上安装包。

```sh
python3 plugin-server/build_plugin.py --variant online
```

## 推荐服务

`plugin-server/` 包含 FastAPI 服务、商品目录、商城素材和发布脚本。需要 Python 3.11+。从仓库根目录启动开发实例。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r plugin-server/requirements.txt
.venv/bin/python -m uvicorn server:app --app-dir plugin-server --host 127.0.0.1 --port 8126
```

服务可根据商品、品类或规格直接匹配目录。配置 OpenAI 兼容模型后，模型可从目录候选中协助选择商品，并为文字链挑选贴合对话的商品事实。模型设置可通过后台保存，也可用 `ONEAPI_BASE_URL`、`AD_MODEL`、`ONEAPI_API_KEY` 配置。模型启用时，相关对话片段会发送到配置的模型端点。部署参数见 `plugin-server/.env.example`。

线上研究后台使用 `ADS_ADMIN_USER` 与 `ADS_ADMIN_PASSWORD`。同一个广告编号关联展示、点击、商品浏览、加购和下单。可在后台对照文字链文案与行为明细。[线上效果后台](https://shop.kyan.uno/shop/admin/)

## 发布与验证

`plugin-server/deploy/` 含 Nginx 和服务发布模板。同步发布前需要部署服务器的 SSH 权限。使用 `--host` 或 `ADS_SYNC_HOST` 传入地址，用 `--key` 指定已有的 SSH 密钥文件。

```sh
.venv/bin/python plugin-server/deploy/sync_store.py sync --check
.venv/bin/python -m unittest discover -s plugin-server/tests
.venv/bin/python -m unittest discover -s Ads/tests
.venv/bin/python -m unittest discover -s plugin-server/deploy -p 'test_*.py'
```

浏览器测试使用 Playwright 和 Chromium。安装 `playwright-core` 后，设置 `CHROMIUM_PATH` 指向本机 Chrome 或 Edge，再运行 `node --test plugin/tests/*.test.cjs`。
