"""Proxy API for forwarding requests to external APIs (avoids CORS issues)."""
import httpx
from fastapi import APIRouter, HTTPException, Request, UploadFile, File, Form
from fastapi.responses import JSONResponse
from typing import Optional


def create_proxy_router() -> APIRouter:
    """Create the proxy API router."""
    router = APIRouter(prefix="/proxy", tags=["proxy"])

    @router.get("/{path:path}")
    async def proxy_get(request: Request, path: str, target_url: str):
        """Proxy GET requests to external API."""
        # Get all query params except target_url
        params = dict(request.query_params)
        params.pop("target_url", None)

        full_url = f"{target_url.rstrip('/')}/{path.lstrip('/')}"
        if params:
            query_string = "&".join(f"{k}={v}" for k, v in params.items())
            full_url += f"?{query_string}"

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.get(full_url)
                try:
                    return JSONResponse(content=response.json(), status_code=response.status_code)
                except Exception:
                    return JSONResponse(content={"raw": response.text}, status_code=response.status_code)
        except httpx.TimeoutException:
            raise HTTPException(status_code=504, detail="Request timed out")
        except httpx.ConnectError:
            raise HTTPException(status_code=502, detail="Cannot connect to target API")
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    @router.post("/{path:path}")
    async def proxy_post(
        request: Request,
        path: str,
        target_url: str,
        # File uploads
        zip_file: Optional[UploadFile] = File(None),
        file: Optional[UploadFile] = File(None),
        # Form fields for /process endpoint
        cvat_url: Optional[str] = Form(None),
        cvat_server: Optional[str] = Form(None),
        cvat_username: Optional[str] = Form(None),
        cvat_password: Optional[str] = Form(None),
        project_name: Optional[str] = Form(None),
        task_name: Optional[str] = Form(None),
        subset: Optional[str] = Form(None),
        prompt_mode: Optional[str] = Form(None),
        yolo_model: Optional[str] = Form(None),
        use_sam: Optional[str] = Form(None),
        sam_model: Optional[str] = Form(None),
        conf_threshold: Optional[str] = Form(None),
        text_prompt: Optional[str] = Form(None),
    ):
        """Proxy POST requests to external API."""
        full_url = f"{target_url.rstrip('/')}/{path.lstrip('/')}"

        try:
            async with httpx.AsyncClient(timeout=300.0) as client:
                # Build multipart form data
                files = {}
                data = {}

                # Handle file uploads
                if zip_file and zip_file.filename:
                    content = await zip_file.read()
                    files["zip_file"] = (zip_file.filename, content, zip_file.content_type or "application/zip")

                if file and file.filename:
                    content = await file.read()
                    files["file"] = (file.filename, content, file.content_type or "application/octet-stream")

                # Add form fields if provided
                if cvat_url: data["cvat_url"] = cvat_url
                if cvat_server: data["cvat_server"] = cvat_server
                if cvat_username: data["cvat_username"] = cvat_username
                if cvat_password: data["cvat_password"] = cvat_password
                if project_name: data["project_name"] = project_name
                if task_name: data["task_name"] = task_name
                if subset: data["subset"] = subset
                if prompt_mode: data["prompt_mode"] = prompt_mode
                if yolo_model: data["yolo_model"] = yolo_model
                if use_sam: data["use_sam"] = use_sam
                if sam_model: data["sam_model"] = sam_model
                if conf_threshold: data["conf_threshold"] = conf_threshold
                if text_prompt: data["text_prompt"] = text_prompt

                # Make the request
                if files:
                    response = await client.post(full_url, files=files, data=data)
                elif data:
                    response = await client.post(full_url, data=data)
                else:
                    response = await client.post(full_url)

                try:
                    return JSONResponse(content=response.json(), status_code=response.status_code)
                except Exception:
                    return JSONResponse(content={"raw": response.text}, status_code=response.status_code)

        except httpx.TimeoutException:
            raise HTTPException(status_code=504, detail="Request timed out")
        except httpx.ConnectError:
            raise HTTPException(status_code=502, detail="Cannot connect to target API")
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))

    return router
