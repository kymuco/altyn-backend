"""Bound HTTP request bodies before JSON or multipart parsing."""
from starlette.responses import JSONResponse

class RequestBodyLimit:
    JSON_LIMIT=1_000_000
    UPLOAD_LIMIT=6_000_000

    def __init__(self,app):
        self.app=app

    async def __call__(self,scope,receive,send):
        if scope["type"]!="http":
            await self.app(scope,receive,send)
            return
        limit=self.UPLOAD_LIMIT if scope["path"]=="/api/v1/rotations/import" else self.JSON_LIMIT
        async def reject(status,detail):
            await JSONResponse({"detail":detail},status_code=status)(scope,receive,send)
        for key,value in scope.get("headers",()):
            if key.lower()!=b"content-length": continue
            try: size=int(value)
            except ValueError:
                await reject(400,"INVALID_CONTENT_LENGTH")
                return
            if size<0:
                await reject(400,"INVALID_CONTENT_LENGTH")
                return
            if size>limit:
                await reject(413,"REQUEST_TOO_LARGE")
                return
        chunks=[]
        size=0
        while True:
            msg=await receive()
            if msg["type"]=="http.disconnect": return
            if msg["type"]!="http.request": continue
            chunk=msg.get("body",b"")
            size+=len(chunk)
            if size>limit:
                await reject(413,"REQUEST_TOO_LARGE")
                return
            if chunk: chunks.append(chunk)
            if not msg.get("more_body",False): break
        body=b"".join(chunks)
        chunks.clear()
        sent=False
        async def replay():
            nonlocal sent
            if not sent:
                sent=True
                return {"type":"http.request","body":body,"more_body":False}
            return await receive()
        await self.app(scope,replay,send)
