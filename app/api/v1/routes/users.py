import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import get_current_user, hash_password, require_admin, verify_password
from app.db.database import get_db
from app.models import User
from app.schemas.schemas import PasswordChange, UserOut, UserUpdate

router = APIRouter()


async def _get_user_or_404(user_id: str, db: AsyncSession) -> User:
    """Busca utilizador por ID. Lança 404 se não existir."""
    result = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Utilizador não encontrado")
    return user


# ─── GET /me ─────────────────────────────────────────────────────────────────

@router.get("/me", response_model=UserOut)
async def obter_meu_perfil(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Retorna o perfil do utilizador autenticado."""
    user = await _get_user_or_404(current_user["sub"], db)
    return user


@router.get("/", response_model=list[UserOut])
async def listar_utilizadores(
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Lista todos os utilizadores (apenas admin)."""
    result = await db.execute(select(User).options(selectinload(User.role_rel)))
    return result.scalars().all()


# ─── PUT /me ─────────────────────────────────────────────────────────────────

@router.put("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Atualiza o nome e/ou email de um utilizador (próprio ou admin)."""
    if current_user["sub"] != str(user_id) and current_user.get("role") not in ("admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Não tens permissão para editar este utilizador",
        )

    user = await _get_user_or_404(str(user_id), db)

    if body.email and body.email != user.email:
        result = await db.execute(select(User).where(User.email == body.email))
        if result.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email já está em uso",
            )
        user.email = body.email

    if body.nome is not None:
        user.nome = body.nome

    return user


# ─── PUT /me/password ────────────────────────────────────────────────────────


@router.put("/me/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_my_password(
    body: PasswordChange,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Altera a password do próprio utilizador."""
    user_id = uuid.UUID(current_user["sub"])
    user = await _get_user_or_404(str(user_id), db)

    if not verify_password(body.senha_atual, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Senha atual incorreta",
        )

    user.password_hash = hash_password(body.nova_senha)


@router.put("/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    user_id: uuid.UUID,
    body: PasswordChange,
    db: AsyncSession = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Altera a password de um utilizador (próprio ou admin)."""
    if current_user["sub"] != str(user_id) and current_user.get("role") not in ("admin", "administrador"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Não tens permissão para alterar a password deste utilizador",
        )

    user = await _get_user_or_404(str(user_id), db)

    if not verify_password(body.senha_atual, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Senha atual incorreta",
        )

    user.password_hash = hash_password(body.nova_senha)
