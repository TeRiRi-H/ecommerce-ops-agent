# 在线部署指南（星帆 · 电商经营 Agent）

本项目已移除对外部 PostgreSQL 的强制依赖，后端自带嵌入式 DuckDB 多店铺沙箱与内存态运行，支持两种低成本在线部署方式。

---

## 方式一：免费公网托管（Vercel 前端 + Render / Hugging Face Spaces 后端）

适合把公网演示链接直接写进简历与作品集，个人零服务器成本。

### 1. 部署后端（Render Web Service 或 HF Spaces Docker）

1. 将本目录（`ecommerce-ops-agent`）推送到你的 GitHub 仓库（建议设为公开或授权给 Render）。
2. 在 Render 新建 **Web Service**，Runtime 选择 **Docker**，Dockerfile Path 填 `Dockerfile.backend`。
3. 配置环境变量：
   - `ENVIRONMENT=production`
   - `CORS_ORIGINS=https://你的vercel域名.vercel.app`
   - `DEMO_MODE_ONLY=true`（**强烈建议公网环境开启**，防访客刷爆个人额度；访客仍可在页面右上角「模型 API 配置」填入自己的 Key 体验 Live LLM）
   - `RATE_LIMIT_RPM=30`
4. 部署完成后记录后端公网地址，例如 `https://xingfan-agent-api.onrender.com`，访问 `/api/health` 确认返回 `{"status":"ok"}`。

### 2. 部署前端（Vercel）

1. 在 Vercel 导入同一仓库，将 **Root Directory** 设置为 `frontend`。
2. 添加环境变量：
   - `NEXT_PUBLIC_API_URL=https://xingfan-agent-api.onrender.com`
3. 点击 **Deploy**。等待构建完成后即可通过 `https://你的vercel域名.vercel.app` 在线访问。

---

## 方式二：自有云服务器（Docker Compose + Nginx 一键部署）

适合阿里云 / 腾讯云轻量应用服务器，国内访问稳定且无冷启动延迟。

### 1. 服务器准备与启动

```bash
git clone <你的仓库地址> ecommerce-ops-agent
cd ecommerce-ops-agent

cp .env.example .env
# 按需修改 .env 中的 CORS_ORIGINS、NEXT_PUBLIC_API_URL（填服务器域名或公网IP）
docker compose up -d --build
```

查看运行状态：

```bash
docker compose ps
curl http://127.0.0.1:8000/api/health
```

### 2. Nginx 反向代理（含 SSE 流式必须关闭缓冲）

```nginx
server {
    listen 80;
    server_name your-domain.com;

    # 前端 Next.js
    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    # 后端 FastAPI + SSE 流式接口
    location /api/ {
        proxy_pass http://127.0.0.1:8000/api/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;

        # SSE 实时流式输出关键配置：关闭缓冲，防止日报/SQL进度卡顿后一次性吐出
        proxy_buffering off;
        proxy_cache off;
        chunked_transfer_encoding on;
        proxy_read_timeout 120s;
    }
}
```

配置 HTTPS（推荐 Certbot）：

```bash
sudo certbot --nginx -d your-domain.com
```

若使用同域反代（`https://your-domain.com/api/...`），在 `.env` 中将 `NEXT_PUBLIC_API_URL=https://your-domain.com` 即可完全规避浏览器跨域问题。
