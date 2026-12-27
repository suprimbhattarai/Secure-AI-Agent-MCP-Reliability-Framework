import os,httpx
from mcp.server.fastmcp import FastMCP
mcp=FastMCP("openweather-readonly")
@mcp.tool()
async def weather_current(city:str)->str:
 """Retrieve current weather for a city."""
 key=os.getenv("OPENWEATHER_API_KEY")
 if not key:return "Weather integration not configured: OPENWEATHER_API_KEY missing."
 async with httpx.AsyncClient(timeout=15) as c:
  r=await c.get("https://api.openweathermap.org/data/2.5/weather",params={"q":city,"appid":key,"units":"metric"});r.raise_for_status();d=r.json()
  return str({"city":d.get("name"),"temperature_c":d.get("main",{}).get("temp"),"description":d.get("weather",[{}])[0].get("description"),"humidity":d.get("main",{}).get("humidity")})
@mcp.tool()
async def weather_forecast(city:str)->str:
 """Retrieve five-day weather forecast for a city."""
 key=os.getenv("OPENWEATHER_API_KEY")
 if not key:return "Weather integration not configured: OPENWEATHER_API_KEY missing."
 async with httpx.AsyncClient(timeout=15) as c:
  r=await c.get("https://api.openweathermap.org/data/2.5/forecast",params={"q":city,"appid":key,"units":"metric"});r.raise_for_status();d=r.json()
  return str([{"time":x.get("dt_txt"),"temp_c":x.get("main",{}).get("temp"),"description":x.get("weather",[{}])[0].get("description")} for x in d.get("list",[])[:10]])
if __name__=="__main__":mcp.run()
