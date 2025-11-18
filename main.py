import os
from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import APIKeyHeader
from pydantic import BaseModel
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY")
MY_PROXY_API_KEY = os.getenv("MY_PROXY_API_KEY")

if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
    raise RuntimeError("Supabase config missing")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)

app = FastAPI(
    title="Retail Bot API",
    description="Secure proxy API for a retail Custom GPT."
)

api_key_header = APIKeyHeader(name="X-API-Key")


async def get_api_key(key: str = Depends(api_key_header)):
    if not MY_PROXY_API_KEY:
        raise HTTPException(status_code=500, detail="API Key not configured on server")
    if key != MY_PROXY_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API Key")
    return key


class Product(BaseModel):
    id: int
    name: str
    description: str | None
    price: float
    inventory_count: int


class OrderRequest(BaseModel):
    product_id: int
    quantity: int
    customer_name: str


class OrderResponse(BaseModel):
    order_id: int
    status: str
    customer_name: str
    product_name: str
    total_price: float


@app.get(
    "/products",
    response_model=list[Product],
    summary="Get all available products",
    dependencies=[Depends(get_api_key)],
)
async def get_products():
    try:
        response = supabase.table("products").select(
            "id, name, description, price, inventory_count"
        ).gt("inventory_count", 0).execute()
        return response.data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post(
    "/orders",
    response_model=OrderResponse,
    summary="Create a new customer order",
    dependencies=[Depends(get_api_key)],
)
async def create_order(order: OrderRequest):
    try:
        product_response = supabase.table("products").select(
            "name, price, inventory_count"
        ).eq("id", order.product_id).single().execute()

        product_data = product_response.data
        if not product_data:
            raise HTTPException(status_code=404, detail="Product not found")

        if product_data["inventory_count"] < order.quantity:
            raise HTTPException(
                status_code=400,
                detail=f"Not enough inventory. Only {product_data['inventory_count']} left.",
            )

        order_response = supabase.table("orders").insert({
            "product_id": order.product_id,
            "quantity": order.quantity,
            "customer_name": order.customer_name,
        }).execute()

        new_order = order_response.data[0]

        new_inventory = product_data["inventory_count"] - order.quantity
        supabase.table("products").update(
            {"inventory_count": new_inventory}
        ).eq("id", order.product_id).execute()

        total_price = float(product_data["price"]) * order.quantity

        return OrderResponse(
            order_id=new_order["id"],
            status=new_order["status"],
            customer_name=new_order["customer_name"],
            product_name=product_data["name"],
            total_price=total_price,
        )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
