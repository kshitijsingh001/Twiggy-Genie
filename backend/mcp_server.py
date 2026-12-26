from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from . import service as s

mcp = FastMCP("twiggy", stateless_http=True, json_response=True,
              transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

def me(ctx: Context):
    u = s.user_for(ctx.request_context.request.headers.get("authorization", "").removeprefix("Bearer "))
    if not u: raise s.Fail("unauthorized")
    return u

@mcp.tool()
def search_restaurants(ctx: Context, query: str = "", cuisine: str = "", max_price: int = 100000, min_rating: float = 0, max_eta: int = 1000, min_spice: int = 0) -> dict:
    """Find safe dishes from open restaurants. query matches dish or restaurant name."""
    return s.search(me(ctx), query, cuisine, max_price, min_rating, max_eta, min_spice)
@mcp.tool()
def get_menu(ctx: Context, restaurant_id: str) -> dict:
    """Menu filtered for this user."""
    return s.menu(me(ctx), restaurant_id)
@mcp.tool()
def add_to_cart(ctx: Context, dish_id: str, quantity: int = 1) -> dict:
    """Add a quantity; negative removes."""
    return s.add_to_cart(me(ctx), dish_id, quantity)
@mcp.tool()
def view_cart(ctx: Context) -> dict:
    """Show the cart."""
    return s.view_cart(me(ctx))
@mcp.tool()
def preview_order(ctx: Context, max_total: int = 0) -> dict:
    """Preview and get a confirmation id. Wait for the user's yes."""
    return s.preview_order(me(ctx), max_total)
@mcp.tool()
def place_order(ctx: Context, confirmation_id: str, confirm_high_value: bool = False) -> dict:
    """Place a previewed order after the user agreed."""
    return s.place_order(me(ctx), confirmation_id, confirm_high_value)
@mcp.tool()
def track_order(ctx: Context, order_id: int) -> dict:
    """Order status."""
    return s.track_order(me(ctx), order_id)
@mcp.tool()
def cancel_order(ctx: Context, order_id: int) -> dict:
    """Cancel before preparation starts."""
    return s.cancel_order(me(ctx), order_id)
