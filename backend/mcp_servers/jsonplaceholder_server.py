import httpx
from mcp.server.fastmcp import FastMCP
mcp=FastMCP("jsonplaceholder-readonly")
@mcp.tool()
async def demo_get_users()->str:
 """Retrieve demonstration users."""
 async with httpx.AsyncClient(timeout=15) as c:
  r=await c.get("https://jsonplaceholder.typicode.com/users");r.raise_for_status()
  return str([{"id":x["id"],"name":x["name"],"username":x["username"],"email":x["email"]} for x in r.json()])
@mcp.tool()
async def demo_get_user(user_id:int)->str:
 """Retrieve a demonstration user by ID (1-10)."""
 if not 1<=user_id<=10:raise ValueError("user_id must be 1 through 10")
 async with httpx.AsyncClient(timeout=15) as c:
  r=await c.get(f"https://jsonplaceholder.typicode.com/users/{user_id}");r.raise_for_status();return str(r.json())
@mcp.tool()
async def demo_get_posts(user_id:int|None=None)->str:
 """Retrieve demonstration posts, optionally filtered by user ID."""
 async with httpx.AsyncClient(timeout=15) as c:
  r=await c.get("https://jsonplaceholder.typicode.com/posts",params={"userId":user_id} if user_id else {});r.raise_for_status()
  return str([{"id":x["id"],"userId":x["userId"],"title":x["title"],"body":x["body"][:250]} for x in r.json()[:20]])
if __name__=="__main__":mcp.run()
