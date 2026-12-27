import os,base64,httpx
from mcp.server.fastmcp import FastMCP
mcp=FastMCP("github-readonly")
def headers():
 h={"Accept":"application/vnd.github+json"}
 if os.getenv("GITHUB_TOKEN"):h["Authorization"]="Bearer "+os.environ["GITHUB_TOKEN"]
 return h
@mcp.tool()
async def github_get_repo(owner:str,repo:str)->str:
 """Retrieve public repository metadata."""
 async with httpx.AsyncClient(timeout=15) as c:
  r=await c.get(f"https://api.github.com/repos/{owner}/{repo}",headers=headers());r.raise_for_status();d=r.json()
  return str({k:d.get(k) for k in ["full_name","description","html_url","default_branch","stargazers_count","open_issues_count"]})
@mcp.tool()
async def github_list_issues(owner:str,repo:str,state:str="open")->str:
 """List repository issues. state is open, closed, or all."""
 if state not in {"open","closed","all"}:raise ValueError("Invalid state")
 async with httpx.AsyncClient(timeout=15) as c:
  r=await c.get(f"https://api.github.com/repos/{owner}/{repo}/issues",params={"state":state,"per_page":20},headers=headers());r.raise_for_status()
  return str([{"number":x["number"],"title":x["title"],"state":x["state"],"url":x["html_url"]} for x in r.json() if "pull_request" not in x])
@mcp.tool()
async def github_get_file(owner:str,repo:str,path:str,ref:str="HEAD")->str:
 """Retrieve a bounded text file from a repository."""
 async with httpx.AsyncClient(timeout=15) as c:
  r=await c.get(f"https://api.github.com/repos/{owner}/{repo}/contents/{path}",params={"ref":ref},headers=headers());r.raise_for_status();d=r.json()
  return base64.b64decode(d["content"]).decode(errors="replace")[:10000] if d.get("encoding")=="base64" else "Unsupported file encoding"
if __name__=="__main__":mcp.run()
