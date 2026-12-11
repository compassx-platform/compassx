def _bind():
    import app.ai_gateway.http.providers.prelude as prelude
    target = globals()
    for key, value in vars(prelude).items():
        if not key.startswith("__"):
            target[key] = value


_bind()


def delete_provider(
    provider_id: int,
    request: Request,
    db: Session = Depends(get_account_db),
):
    """Delete an AI Provider."""
    provider = db.query(AIProvider).filter(AIProvider.id == provider_id).first()
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")
    db.delete(provider)
    from app.catalog.secrets.service import AI_PROVIDER, clear_consumer_bindings
    clear_consumer_bindings(db, consumer_type=AI_PROVIDER, consumer_id=str(provider_id))
    db.commit()
    return None
