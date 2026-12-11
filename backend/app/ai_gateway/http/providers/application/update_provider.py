def _bind():
    import app.ai_gateway.http.providers.prelude as prelude
    target = globals()
    for key, value in vars(prelude).items():
        if not key.startswith("__"):
            target[key] = value


_bind()


def update_provider(
    provider_id: int,
    body: AIProviderUpdate,
    request: Request,
    db: Session = Depends(get_account_db),
    guard=None,
):
    """Update AI Provider configuration."""
    provider = db.query(AIProvider).filter(AIProvider.id == provider_id).first()
    if not provider:
        raise HTTPException(status_code=404, detail="Provider not found")

    if body.name is not None:
        provider.name = body.name
    if body.provider_type is not None:
        provider.provider_type = body.provider_type.value if hasattr(body.provider_type, "value") else str(body.provider_type)
    if body.catalog_name is not None:
        provider.catalog_name = body.catalog_name
    if body.schema_name is not None:
        provider.schema_name = body.schema_name
    secret_ref_set = "secret_ref" in (body.model_fields_set if hasattr(body, "model_fields_set") else body.__fields_set__)
    if body.api_key is not None or secret_ref_set:
        from app.catalog.secrets.consumers import apply_provider_secret
        from app.catalog.secrets.errors import CatalogSecretError

        try:
            apply_provider_secret(
                db,
                guard,
                provider,
                api_key=body.api_key,
                secret_ref=body.secret_ref,
                secret_ref_set=secret_ref_set,
            )
        except CatalogSecretError as exc:
            db.rollback()
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
    if body.base_url is not None:
        provider.base_url = body.base_url
    if body.config is not None:
        provider.config = body.config
    if body.is_active is not None:
        provider.is_active = body.is_active
    if body.created_by is not None:
        provider.created_by = body.created_by

    _sync_provider_endpoints(db, provider, body.allowed_models, provider.workspace_id or _get_workspace_id(request))
    db.commit()
    db.refresh(provider)
    return _to_provider_response(provider)
