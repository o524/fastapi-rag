from __future__ import annotations

import json
import hashlib
import os
import re
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from api.auth_routes import get_current_user
from storage.models import AgentApproval, Document, Project
from storage.pgvector_store import get_session

router = APIRouter(prefix="/projects", tags=["项目工作区"])
WORKSPACE_ROOT = (Path(__file__).resolve().parent.parent / "project_workspaces").resolve()
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_TREE_ITEMS = 5000
IGNORED_DIRS = {".git", ".svn", ".hg", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".idea", ".vscode", "target"}
TEXT_EXTENSIONS = {".py", ".c", ".h", ".cpp", ".hpp", ".cc", ".java", ".js", ".ts", ".tsx", ".vue", ".rs", ".go", ".md", ".txt", ".json", ".yaml", ".yml", ".toml", ".ini", ".cmake", ".sh", ".ps1"}


class ProjectCreate(BaseModel):
    name: str = Field(default="", max_length=128)
    description: str = Field(default="", max_length=2000)
    instructions: str = Field(default="", max_length=20000)
    local_path: str | None = Field(default=None, max_length=1024)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2000)
    instructions: str | None = Field(default=None, max_length=20000)
    settings: dict | None = None


class FileWrite(BaseModel):
    content: str = Field(max_length=MAX_FILE_BYTES)


class ProjectAgentRequest(BaseModel):
    prompt: str = Field(min_length=2, max_length=20000)
    paths: list[str] = Field(default_factory=list, max_length=20)
    role: str | None = None


class BatchFileWrite(BaseModel):
    approval_id: str = Field(min_length=1, max_length=64)
    files: list[dict] = Field(min_length=1, max_length=20)


def _changes_hash(files: list[dict]) -> str:
    canonical = json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _can_access(project: Project, user: dict) -> bool:
    return user.get("role") == "admin" or project.owner_id == user.get("user_id", "")


def _get_project(session, project_id: str, user: dict) -> Project:
    project = session.query(Project).filter(Project.id == project_id, Project.deleted_at.is_(None)).first()
    if not project or not _can_access(project, user):
        raise HTTPException(status_code=404, detail="项目不存在")
    return project


def _validate_local_root(raw_path: str) -> Path:
    root = Path(raw_path).expanduser().resolve()
    if not root.is_absolute() or not root.is_dir():
        raise HTTPException(status_code=422, detail="本地项目地址不存在或不是目录")
    if root == Path(root.anchor):
        raise HTTPException(status_code=400, detail="不允许挂载磁盘根目录")
    forbidden = {Path(os.environ.get("WINDIR", "C:/Windows")).resolve(), Path("C:/Program Files").resolve(), Path("C:/Program Files (x86)").resolve()}
    if any(root == item or item in root.parents for item in forbidden):
        raise HTTPException(status_code=400, detail="不允许挂载系统目录")
    if not os.access(root, os.R_OK | os.W_OK):
        raise HTTPException(status_code=403, detail="本地项目目录不可读写")
    return root


def _project_root(project_id: str) -> Path:
    session = get_session()
    try:
        project = session.query(Project).filter(Project.id == project_id, Project.deleted_at.is_(None)).first()
        if not project:
            raise HTTPException(status_code=404, detail="项目不存在")
        local_root = str((project.settings or {}).get("local_root") or "").strip()
        return _validate_local_root(local_root) if local_root else (WORKSPACE_ROOT / project_id).resolve()
    finally:
        session.close()


def _safe_path(project_id: str, relative_path: str) -> Path:
    root = _project_root(project_id)
    candidate = (root / relative_path.replace("\\", "/")).resolve()
    if candidate != root and root not in candidate.parents:
        raise HTTPException(status_code=400, detail="非法文件路径")
    return candidate


def _project_manifest(root: Path) -> list[str]:
    manifest: list[str] = []
    for current, directories, files in os.walk(root, followlinks=False):
        directories[:] = [name for name in directories if name not in IGNORED_DIRS and not (Path(current) / name).is_symlink()]
        for name in files:
            manifest.append((Path(current) / name).relative_to(root).as_posix())
            if len(manifest) >= MAX_TREE_ITEMS:
                return manifest
    return manifest


def _discover_context(root: Path, manifest: list[str], prompt: str, requested: list[str] | None = None) -> tuple[list[str], str]:
    context_paths = list(dict.fromkeys((requested or [])[:20]))
    if not context_paths:
        terms = {term.casefold() for term in re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}|[\u4e00-\u9fff]{2,}", prompt)}
        ranked = []
        for relative in manifest:
            target = (root / relative).resolve()
            if root not in target.parents or target.suffix.casefold() not in TEXT_EXTENSIONS or not target.is_file() or target.stat().st_size > 256 * 1024:
                continue
            try:
                content = target.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            haystack = (relative + "\n" + content[:50000]).casefold()
            score = sum(3 if term in relative.casefold() else 1 for term in terms if term in haystack)
            if score:
                ranked.append((score, relative))
        context_paths = [relative for _, relative in sorted(ranked, reverse=True)[:12]]
        if not context_paths:
            # Vague follow-ups such as “检查问题/实施” still need real project
            # context. Prefer entry/config/source files instead of returning none.
            priority_names = {"readme.md", "pyproject.toml", "package.json", "cmakelists.txt", "makefile", "main.py", "main.c", "app.py"}
            candidates = []
            for relative in manifest:
                target = (root / relative).resolve()
                if root not in target.parents or target.suffix.casefold() not in TEXT_EXTENSIONS or not target.is_file() or target.stat().st_size > 256 * 1024:
                    continue
                score = 10 if target.name.casefold() in priority_names else 1
                score += max(0, 5 - len(Path(relative).parts))
                candidates.append((score, relative))
            context_paths = [relative for _, relative in sorted(candidates, reverse=True)[:12]]
    selected, total = [], 0
    for relative in context_paths:
        target = (root / relative).resolve()
        if root not in target.parents or not target.is_file() or target.stat().st_size > MAX_FILE_BYTES:
            continue
        try:
            content = target.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        total += len(content)
        if total > 200000:
            break
        selected.append(f"--- FILE: {relative} ---\n{content}")
    return context_paths, "\n\n".join(selected)


def get_project_query_context(project_id: str, user: dict, question: str) -> dict:
    """Resolve persisted role and relevant local files for the main chat path."""
    session = get_session()
    try:
        project = _get_project(session, project_id, user)
        settings = project.settings or {}
        instructions = project.instructions or ""
    finally:
        session.close()
    root = _project_root(project_id)
    manifest = _project_manifest(root)
    paths, content = _discover_context(root, manifest, question)
    return {"role": settings.get("role") or "", "instructions": instructions,
            "paths": paths, "content": content, "root": str(root)}


def _serialize(project: Project, document_count: int = 0) -> dict:
    settings = project.settings or {}
    return {
        "id": project.id, "name": project.name, "description": project.description,
        "instructions": project.instructions, "owner_id": project.owner_id,
        "settings": settings, "local_path": settings.get("local_root", ""),
        "workspace_mode": "local" if settings.get("local_root") else "managed",
        "document_count": document_count,
        "created_at": project.created_at.isoformat() if project.created_at else None,
        "updated_at": project.updated_at.isoformat() if project.updated_at else None,
    }


@router.get("")
def list_projects(user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        query = session.query(Project).filter(Project.deleted_at.is_(None))
        if user.get("role") != "admin":
            query = query.filter(Project.owner_id == user.get("user_id", ""))
        projects = query.order_by(Project.updated_at.desc()).all()
        return [_serialize(p, session.query(Document).filter(Document.project_id == p.id, Document.deleted_at.is_(None)).count()) for p in projects]
    finally:
        session.close()


@router.post("", status_code=201)
def create_project(req: ProjectCreate, user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        payload = req.model_dump(exclude={"local_path"})
        settings = {}
        if req.local_path:
            if user.get("role") != "admin":
                raise HTTPException(status_code=403, detail="仅管理员可挂载本地项目目录")
            local_root = _validate_local_root(req.local_path)
            settings["local_root"] = str(local_root)
            if not payload["name"].strip():
                payload["name"] = local_root.name
        if not payload["name"].strip():
            raise HTTPException(status_code=422, detail="项目名称不能为空")
        project = Project(**payload, settings=settings, owner_id=user.get("user_id", ""))
        session.add(project)
        session.commit()
        session.refresh(project)
        root = _safe_path(project.id, "")
        if not req.local_path:
            root.mkdir(parents=True, exist_ok=True)
        return _serialize(project)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@router.get("/{project_id}")
def get_project(project_id: str, user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        return _serialize(_get_project(session, project_id, user))
    finally:
        session.close()


@router.patch("/{project_id}")
def update_project(project_id: str, req: ProjectUpdate, user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        project = _get_project(session, project_id, user)
        for key, value in req.model_dump(exclude_none=True).items():
            if key == "settings":
                project.settings = {**(project.settings or {}), **value}
            else:
                setattr(project, key, value)
        session.commit()
        return _serialize(project)
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@router.delete("/{project_id}")
def delete_project(project_id: str, user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        project = _get_project(session, project_id, user)
        project.deleted_at = datetime.utcnow()
        session.commit()
        return {"message": "项目已归档，工作区文件已保留"}
    finally:
        session.close()


@router.get("/{project_id}/files")
def list_files(project_id: str, user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        _get_project(session, project_id, user)
    finally:
        session.close()
    root = _safe_path(project_id, "")
    root.mkdir(parents=True, exist_ok=True)
    items = []
    for current, directories, files in os.walk(root, followlinks=False):
        directories[:] = [name for name in directories if name not in IGNORED_DIRS and not (Path(current) / name).is_symlink()]
        base = Path(current)
        for name in directories:
            items.append({"path": (base / name).relative_to(root).as_posix(), "type": "directory", "size": 0})
        for name in files:
            path = base / name
            try:
                items.append({"path": path.relative_to(root).as_posix(), "type": "file", "size": path.stat().st_size})
            except OSError:
                continue
        if len(items) >= MAX_TREE_ITEMS:
            break
    return {"root": str(root), "items": sorted(items[:MAX_TREE_ITEMS], key=lambda item: (item["type"] != "directory", item["path"].lower())), "truncated": len(items) >= MAX_TREE_ITEMS}


@router.get("/{project_id}/file")
def read_file(project_id: str, path: str = Query(...), user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        _get_project(session, project_id, user)
    finally:
        session.close()
    target = _safe_path(project_id, path)
    if not target.is_file() or target.stat().st_size > MAX_FILE_BYTES:
        raise HTTPException(status_code=404, detail="文件不存在或过大")
    try:
        return {"path": path, "content": target.read_text(encoding="utf-8")}
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=415, detail="仅支持编辑 UTF-8 文本文件") from exc


@router.put("/{project_id}/file")
def write_file(project_id: str, path: str, req: FileWrite, user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        project = _get_project(session, project_id, user)
        project.updated_at = datetime.utcnow()
        session.commit()
    finally:
        session.close()
    target = _safe_path(project_id, path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(target.suffix + ".tmp")
    temp.write_text(req.content, encoding="utf-8")
    temp.replace(target)
    return {"message": "文件已保存", "path": path, "size": target.stat().st_size}


@router.delete("/{project_id}/file")
def delete_file(project_id: str, path: str, user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        _get_project(session, project_id, user)
    finally:
        session.close()
    target = _safe_path(project_id, path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="文件不存在")
    if target.is_dir():
        if any(target.iterdir()):
            raise HTTPException(status_code=409, detail="目录非空")
        target.rmdir()
    else:
        target.unlink()
    return {"message": "文件已删除"}


@router.post("/{project_id}/agent/propose")
def propose_project_changes(project_id: str, req: ProjectAgentRequest, user: dict = Depends(get_current_user)):
    """Codex-like, review-first multi-file editing. This endpoint never writes files."""
    from api.auth_routes import get_user_role_info
    from rag.generator import generate_answer
    session = get_session()
    try:
        project = _get_project(session, project_id, user)
        instructions = project.instructions or ""
    finally:
        session.close()
    root = _project_root(project_id)
    manifest = _project_manifest(root)
    context_paths, selected_content = _discover_context(root, manifest, req.prompt, req.paths)
    role_info = get_user_role_info(user, req.role)
    system_prompt = (
        "你是项目级软件开发代理。遵守项目指令和所选研发角色，分析多个文件之间的关系。"
        "如需修改，只输出严格 JSON：{\"summary\":\"说明\",\"files\":[{\"path\":\"相对路径\",\"content\":\"完整新内容\"}]}。"
        "不得输出工作区之外路径，不省略未修改但必须保留的代码。若只需解释，files 为空。\n"
        f"角色要求：{role_info.get('prompt_suffix','')}\n项目指令：{instructions}"
    )
    project_context = "项目文件清单：\n" + "\n".join(manifest) + "\n\n" + selected_content
    raw = generate_answer(req.prompt, project_context, system_prompt=system_prompt)
    match = re.search(r"\{[\s\S]*\}", raw)
    try:
        proposal = json.loads(match.group(0) if match else raw)
    except (ValueError, AttributeError):
        return {"summary": raw, "files": [], "context_paths": context_paths, "parse_warning": "模型未返回结构化修改，可继续追问"}
    safe_files = []
    for item in proposal.get("files", [])[:20]:
        path, content = str(item.get("path", "")), item.get("content")
        if not path or not isinstance(content, str) or len(content.encode("utf-8")) > MAX_FILE_BYTES:
            continue
        _safe_path(project_id, path)
        safe_files.append({"path": path, "content": content})
    approval_id = None
    if safe_files:
        session = get_session()
        try:
            approval = AgentApproval(
                project_id=project_id,
                requested_by=user.get("user_id", ""),
                role_key=req.role or "",
                request_text=req.prompt,
                proposed_changes=safe_files,
                payload_hash=_changes_hash(safe_files),
                status="pending",
            )
            session.add(approval)
            session.commit()
            session.refresh(approval)
            approval_id = approval.id
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()
    return {"summary": str(proposal.get("summary", "")), "files": safe_files,
            "context_paths": context_paths, "approval_id": approval_id}


@router.post("/{project_id}/agent/apply")
def apply_project_changes(project_id: str, req: BatchFileWrite, user: dict = Depends(get_current_user)):
    """Apply only the exact, persisted proposal after an explicit user approval."""
    session = get_session()
    try:
        project = _get_project(session, project_id, user)
        approval = session.query(AgentApproval).filter(
            AgentApproval.id == req.approval_id,
            AgentApproval.project_id == project_id,
            AgentApproval.requested_by == user.get("user_id", ""),
        ).with_for_update().first()
        if not approval:
            raise HTTPException(status_code=404, detail="审批记录不存在")
        if approval.status != "pending":
            raise HTTPException(status_code=409, detail=f"审批记录状态为 {approval.status}，不可重复应用")
        if approval.payload_hash != _changes_hash(req.files):
            raise HTTPException(status_code=409, detail="提交内容与已审核提案不一致")
        approval.status = "approved"
        approval.approved_by = user.get("user_id", "")
        approval.approved_at = datetime.utcnow()
        session.commit()
    except HTTPException:
        session.rollback()
        raise
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    validated = []
    for item in req.files:
        path, content = str(item.get("path", "")), item.get("content")
        if not path or not isinstance(content, str) or len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise HTTPException(status_code=422, detail=f"无效文件修改: {path}")
        validated.append((_safe_path(project_id, path), path, content))
    staged = []
    try:
        for target, _, content in validated:
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_suffix(target.suffix + f".{req.approval_id}.agent.tmp")
            temp.write_text(content, encoding="utf-8")
            staged.append((temp, target))
        for temp, target in staged:
            temp.replace(target)
    except Exception as exc:
        for temp, _ in staged:
            temp.unlink(missing_ok=True)
        session = get_session()
        try:
            approval = session.get(AgentApproval, req.approval_id)
            if approval:
                approval.status = "failed"
                approval.error_message = str(exc)[:2000]
                session.commit()
        finally:
            session.close()
        raise HTTPException(status_code=500, detail="应用项目修改失败") from exc
    session = get_session()
    try:
        project = _get_project(session, project_id, user)
        project.updated_at = datetime.utcnow()
        approval = session.get(AgentApproval, req.approval_id)
        if approval:
            approval.status = "applied"
            approval.applied_at = datetime.utcnow()
        session.commit()
    finally:
        session.close()
    return {"message": "修改已应用", "paths": [path for _, path, _ in validated]}
