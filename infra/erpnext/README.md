# Local ERPNext v15 Docker Backup

Use this if the Frappe Cloud trial expires or hits API limits.

## Start local ERPNext v15

```bash
docker compose -f infra/erpnext/docker-compose.yml up -d
```

Wait for `create-site` to finish (`docker compose -f infra/erpnext/docker-compose.yml logs -f create-site`), then open `http://localhost:8080` and sign in as `Administrator` / `admin`.

## Switch FieldSure `.env` to local ERPNext

1. Generate API keys in ERPNext (`User -> Administrator -> API Access -> Generate Keys`) or enable Stock Reservation in `Stock Settings`.
2. Update `.env`:
   - `ERP_MODE=erpnext`
   - `ERP_BASE_URL=http://localhost:8080`
   - `ERP_API_KEY=<key>`
   - `ERP_API_SECRET=<secret>`
3. Seed custom fields, items, warehouses, opening stock, and the Sales Order, then update `ERP_WAREHOUSE_MAP_JSON` and `ERP_RESERVATION_BINDINGS_JSON` in `.env`.
