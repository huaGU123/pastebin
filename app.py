from fastapi import FastAPI, Request, Response
import httpx

app = FastAPI()

TARGET_BASE = "https://hp.tktktk.eu.cc"
TARGET_HOST = "hp.tktktk.eu.cc"

# hop-by-hop 逐跳头与编码/长度头不宜直接原封不动透传
SKIP_REQUEST_HEADERS = {
    "host",
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-length",
}

SKIP_RESPONSE_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-length",
    "content-encoding",
}


@app.on_event("startup")
async def startup_event():
    app.state.client = httpx.AsyncClient(
        timeout=20.0,
        follow_redirects=False,
    )


@app.on_event("shutdown")
async def shutdown_event():
    await app.state.client.aclose()


@app.api_route(
    "/{full_path:path}",
    methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"],
)
async def proxy_all(full_path: str, request: Request):
    # 1. 动态拼接路径与原始查询参数
    clean_path = full_path.lstrip("/")
    target_url = f"{TARGET_BASE}/{clean_path}" if clean_path else f"{TARGET_BASE}/"

    # 2. 动态透传客户端带来的所有请求头
    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in SKIP_REQUEST_HEADERS
    }

    # 3. 动态补充协议与转发相关头（若客户端已带 X-Forwarded-Proto 则保留，否则取当前请求协议）
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    client_ip = request.client.host if request.client else ""
    existing_xff = request.headers.get("x-forwarded-for")

    headers["Host"] = TARGET_HOST
    headers["X-Forwarded-Proto"] = proto
    headers["X-Forwarded-Host"] = request.headers.get("host", "")
    if client_ip:
        headers["X-Forwarded-For"] = (
            f"{existing_xff}, {client_ip}" if existing_xff else client_ip
        )

    body = await request.body()

    try:
        # 保留原始查询参数列表（支持同名多值参数，如 ?tag=a&tag=b）
        upstream_resp = await app.state.client.request(
            method=request.method,
            url=target_url,
            params=list(request.query_params.multi_items()),
            headers=headers,
            content=body,
            cookies=request.cookies,
        )
    except httpx.RequestError as exc:
        return Response(
            content=f"Upstream proxy error: {exc}",
            status_code=502,
            media_type="text/plain; charset=utf-8",
        )

    response_headers = {
        key: value
        for key, value in upstream_resp.headers.items()
        if key.lower() not in SKIP_RESPONSE_HEADERS
    }

    return Response(
        content=upstream_resp.content,
        status_code=upstream_resp.status_code,
        headers=response_headers,
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=3000)
