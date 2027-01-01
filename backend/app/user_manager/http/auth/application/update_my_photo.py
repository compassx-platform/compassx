"""Set or clear the signed-in user's own profile photo."""
import base64
import binascii


def _bind():
    import app.user_manager.http.auth.prelude as prelude
    target = globals()
    for key, value in vars(prelude).items():
        if not key.startswith("__"):
            target[key] = value


_bind()

# The browser sends a 256px square, which is far below this.
MAX_PHOTO_BYTES = 200_000


def _matches_type(media_type: str, raw: bytes) -> bool:
    if media_type == "image/jpeg":
        return raw.startswith(b"\xff\xd8\xff")
    if media_type == "image/png":
        return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if media_type == "image/webp":
        return raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    return False


def _clean_photo(photo: str) -> str:
    too_large = HTTPException(status_code=413, detail="The photo must be under 200 KB.")
    # Base64 is 4/3 of the original size. Reject before decoding.
    if len(photo) > MAX_PHOTO_BYTES * 4 // 3 + 100:
        raise too_large
    header, _, encoded = photo.strip().partition(",")
    media_type = header.removeprefix("data:").removesuffix(";base64")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raw = b""
    if header != f"data:{media_type};base64" or not _matches_type(media_type, raw):
        raise HTTPException(status_code=400, detail="The photo must be a JPEG, PNG, or WebP image.")
    if len(raw) > MAX_PHOTO_BYTES:
        raise too_large
    return f"{header},{encoded}"


def update_my_photo(
    body: PhotoIn,
    user: UmUser = Depends(get_current_um_user),
    account_db: Session = Depends(get_account_db),
):
    # Service principals also resolve to a UmUser, but have no um_users row.
    if account_db.get(UmUser, user.id) is None:
        raise HTTPException(status_code=403, detail="Only users can have a photo.")

    row = account_db.get(UmUserPhoto, user.id)
    if not body.photo:
        if row is not None:
            account_db.delete(row)
            account_db.commit()
        return PhotoOut(photo=None)

    data_url = _clean_photo(body.photo)
    if row is None:
        account_db.add(UmUserPhoto(user_id=user.id, data_url=data_url))
    else:
        row.data_url = data_url
    account_db.commit()
    return PhotoOut(photo=data_url)
