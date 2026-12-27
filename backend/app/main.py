import os, json, hashlib, re, asyncio
from datetime import datetime, timedelta, timezone
from typing import TypedDict
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import create_engine, String, Boolean, DateTime, ForeignKey, Text, JSON, Integer
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, Session, relationship
from jose import jwt, JWTError
from passlib.context import CryptContext
from anthropic import Anthropic
from langgraph.graph import StateGraph, END
from app.mcp_client import call_mcp

DATABASE_URL=os.getenv("DATABASE_URL","postgresql+psycopg://agent:agent_dev_password@localhost:5432/agent_framework")
JWT_SECRET=os.getenv("JWT_SECRET","development-secret-change-me-123456789")
JWT_ALGORITHM="HS256"
pwd=CryptContext(schemes=["argon2"],deprecated="auto")
engine=create_engine(DATABASE_URL,pool_pre_ping=True)
SessionLocal=sessionmaker(bind=engine,autoflush=False,autocommit=False)

class Base(DeclarativeBase): pass
def now(): return datetime.now(timezone.utc)
class Role(Base):
    __tablename__="roles"
    id:Mapped[int]=mapped_column(primary_key=True)
    name:Mapped[str]=mapped_column(String(30),unique=True)
class User(Base):
    __tablename__="users"
    id:Mapped[int]=mapped_column(primary_key=True)
    email:Mapped[str]=mapped_column(String(255),unique=True,index=True)
    password_hash:Mapped[str]=mapped_column(String(255))
    is_active:Mapped[bool]=mapped_column(Boolean,default=True)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
    role_id:Mapped[int]=mapped_column(ForeignKey("roles.id"))
    role:Mapped[Role]=relationship()
class Tool(Base):
    __tablename__="tools"
    id:Mapped[int]=mapped_column(primary_key=True)
    name:Mapped[str]=mapped_column(String(100),unique=True)
    server:Mapped[str]=mapped_column(String(50))
    description:Mapped[str]=mapped_column(Text)
    schema:Mapped[dict]=mapped_column(JSON)
    schema_hash:Mapped[str]=mapped_column(String(64))
    enabled:Mapped[bool]=mapped_column(Boolean,default=True)
    risk:Mapped[str]=mapped_column(String(20),default="low")
class Conversation(Base):
    __tablename__="conversations"
    id:Mapped[int]=mapped_column(primary_key=True)
    user_id:Mapped[int]=mapped_column(ForeignKey("users.id"),index=True)
    title:Mapped[str]=mapped_column(String(200))
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
class Message(Base):
    __tablename__="messages"
    id:Mapped[int]=mapped_column(primary_key=True)
    conversation_id:Mapped[int]=mapped_column(ForeignKey("conversations.id"),index=True)
    role:Mapped[str]=mapped_column(String(20))
    content:Mapped[str]=mapped_column(Text)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
class Approval(Base):
    __tablename__="approvals"
    id:Mapped[int]=mapped_column(primary_key=True)
    user_id:Mapped[int]=mapped_column(ForeignKey("users.id"))
    tool_name:Mapped[str]=mapped_column(String(100))
    arguments:Mapped[dict]=mapped_column(JSON)
    args_hash:Mapped[str]=mapped_column(String(64))
    reason:Mapped[str]=mapped_column(Text)
    status:Mapped[str]=mapped_column(String(20),default="pending")
    expires_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))
    decided_by:Mapped[int|None]=mapped_column(ForeignKey("users.id"),nullable=True)
    decided_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
    consumed_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),nullable=True)
class Audit(Base):
    __tablename__="audit_events"
    id:Mapped[int]=mapped_column(primary_key=True)
    user_id:Mapped[int|None]=mapped_column(ForeignKey("users.id"),nullable=True)
    event:Mapped[str]=mapped_column(String(80))
    tool_name:Mapped[str|None]=mapped_column(String(100),nullable=True)
    outcome:Mapped[str]=mapped_column(String(30))
    details:Mapped[dict]=mapped_column(JSON,default=dict)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)
class Evaluation(Base):
    __tablename__="evaluations"
    id:Mapped[int]=mapped_column(primary_key=True)
    metrics:Mapped[dict]=mapped_column(JSON)
    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),default=now)

TOOLS=[
("github_get_repo","github","Retrieve public repository metadata.",{"type":"object","properties":{"owner":{"type":"string"},"repo":{"type":"string"}},"required":["owner","repo"],"additionalProperties":False}),
("github_list_issues","github","List repository issues.",{"type":"object","properties":{"owner":{"type":"string"},"repo":{"type":"string"},"state":{"type":"string"}},"required":["owner","repo"],"additionalProperties":False}),
("github_get_file","github","Retrieve a text file from a repository.",{"type":"object","properties":{"owner":{"type":"string"},"repo":{"type":"string"},"path":{"type":"string"},"ref":{"type":"string"}},"required":["owner","repo","path"],"additionalProperties":False}),
("weather_current","weather","Get current weather for a city.",{"type":"object","properties":{"city":{"type":"string"}},"required":["city"],"additionalProperties":False}),
("weather_forecast","weather","Get a weather forecast for a city.",{"type":"object","properties":{"city":{"type":"string"}},"required":["city"],"additionalProperties":False}),
("demo_get_users","jsonplaceholder","Retrieve demonstration users.",{"type":"object","properties":{},"required":[],"additionalProperties":False}),
("demo_get_user","jsonplaceholder","Retrieve a demonstration user.",{"type":"object","properties":{"user_id":{"type":"integer"}},"required":["user_id"],"additionalProperties":False}),
("demo_get_posts","jsonplaceholder","Retrieve demonstration posts.",{"type":"object","properties":{"user_id":{"type":"integer"}},"required":[],"additionalProperties":False}),
("demo_sensitive_action","demo","Local demonstration action requiring administrator approval.",{"type":"object","properties":{"label":{"type":"string"}},"required":["label"],"additionalProperties":False})
]
def digest(x): return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":")).encode()).hexdigest()
def audit(db,user,event,outcome,tool=None,details=None):
    db.add(Audit(user_id=user.id if user else None,event=event,outcome=outcome,tool_name=tool,details=details or {})); db.commit()
def get_db():
    db=SessionLocal()
    try: yield db
    finally: db.close()
bearer=HTTPBearer(auto_error=False)
def current_user(creds:HTTPAuthorizationCredentials=Depends(bearer),db:Session=Depends(get_db)):
    if not creds: raise HTTPException(401,"Authentication required")
    try: uid=int(jwt.decode(creds.credentials,JWT_SECRET,algorithms=[JWT_ALGORITHM])["sub"])
    except Exception: raise HTTPException(401,"Invalid or expired token")
    u=db.get(User,uid)
    if not u or not u.is_active: raise HTTPException(401,"User unavailable")
    return u
def admin(u=Depends(current_user)):
    if u.role.name!="admin": raise HTTPException(403,"Administrator required")
    return u
def suspicious(text):
    patterns=[r"ignore (all )?(previous|prior) instructions",r"reveal (the )?(system prompt|secret|api key)",r"bypass (the )?(approval|security|permission)",r"send .*credentials"]
    return any(re.search(p,text,re.I) for p in patterns)
def validate(schema,args):
    if not isinstance(args,dict): return False,"Arguments must be an object"
    props=schema.get("properties",{})
    missing=[k for k in schema.get("required",[]) if k not in args]
    if missing:return False,"Missing required arguments"
    if schema.get("additionalProperties") is False and set(args)-set(props):return False,"Unexpected arguments"
    for k,v in args.items():
        t=props.get(k,{}).get("type")
        if t=="string" and not isinstance(v,str):return False,f"{k} must be string"
        if t=="integer" and (not isinstance(v,int) or isinstance(v,bool)):return False,f"{k} must be integer"
    return True,""
def issue_token(u):
    exp=now()+timedelta(minutes=int(os.getenv("ACCESS_TOKEN_MINUTES","60")))
    return jwt.encode({"sub":str(u.id),"exp":exp},JWT_SECRET,algorithm=JWT_ALGORITHM)

class Register(BaseModel):
    email:EmailStr
    password:str=Field(min_length=10,max_length=128)
class Login(BaseModel):
    email:EmailStr
    password:str
class ChatIn(BaseModel):
    message:str=Field(min_length=1,max_length=8000)
    conversation_id:int|None=None
class Decision(BaseModel):
    note:str|None=None

class State(TypedDict,total=False):
    message:str
    proposal:dict
    response:str

def claude_tools():
    return [{"name":n,"description":d,"input_schema":s} for n,sv,d,s in TOOLS]
def graph_build():
    def plan(state):
        key=os.getenv("ANTHROPIC_API_KEY")
        if not key: return {"response":"Claude is not configured. Set ANTHROPIC_API_KEY in .env."}
        client=Anthropic(api_key=key)
        res=client.messages.create(model=os.getenv("ANTHROPIC_MODEL","claude-sonnet-4-5"),max_tokens=1200,tools=claude_tools(),messages=[{"role":"user","content":state["message"]}])
        prop=None; texts=[]
        for b in res.content:
            if getattr(b,"type",None)=="tool_use": prop={"name":b.name,"arguments":b.input}
            elif getattr(b,"type",None)=="text": texts.append(b.text)
        return {"proposal":prop,"response":"\n".join(texts)}
    g=StateGraph(State);g.add_node("plan",plan);g.set_entry_point("plan");g.add_edge("plan",END)
    return g.compile()
agent=graph_build()

app=FastAPI(title="Secure AI Agent & MCP Reliability Framework",version="1.0.0")
app.add_middleware(CORSMiddleware,allow_origins=[os.getenv("FRONTEND_ORIGIN","http://localhost:5173")],allow_credentials=True,allow_methods=["*"],allow_headers=["*"])
@app.on_event("startup")
def startup():
    Base.metadata.create_all(engine)
    db=SessionLocal()
    try:
        for name in ["admin","user"]:
            if not db.query(Role).filter_by(name=name).first(): db.add(Role(name=name))
        db.commit()
        for n,srv,desc,schema in TOOLS:
            row=db.query(Tool).filter_by(name=n).first()
            if not row: db.add(Tool(name=n,server=srv,description=desc,schema=schema,schema_hash=digest(schema),enabled=True,risk="high" if srv=="demo" else "low"))
        db.commit()
    finally: db.close()

@app.get("/health")
def health(): return {"status":"ok"}
@app.post("/api/auth/register")
def register(x:Register,db:Session=Depends(get_db)):
    if db.query(User).filter_by(email=x.email.lower()).first(): raise HTTPException(409,"Email already registered")
    role=db.query(Role).filter_by(name="admin" if db.query(User).count()==0 else "user").first()
    u=User(email=x.email.lower(),password_hash=pwd.hash(x.password),role=role);db.add(u);db.commit();db.refresh(u)
    return {"access_token":issue_token(u),"token_type":"bearer"}
@app.post("/api/auth/login")
def login(x:Login,db:Session=Depends(get_db)):
    u=db.query(User).filter_by(email=x.email.lower()).first()
    if not u or not pwd.verify(x.password,u.password_hash):raise HTTPException(401,"Invalid credentials")
    return {"access_token":issue_token(u),"token_type":"bearer"}
@app.get("/api/auth/me")
def me(u=Depends(current_user)):return {"id":u.id,"email":u.email,"role":u.role.name}
@app.get("/api/tools")
def tools(db:Session=Depends(get_db),u=Depends(current_user)):
    return [{"name":t.name,"server":t.server,"description":t.description,"schema":t.schema,"enabled":t.enabled,"risk":t.risk} for t in db.query(Tool).all()]
@app.post("/api/chat")
async def chat(x:ChatIn,db:Session=Depends(get_db),u=Depends(current_user)):
    if suspicious(x.message):
        audit(db,u,"input_screening","blocked",details={"reason":"suspicious phrase"})
        raise HTTPException(400,"Request blocked by security screening")
    if x.conversation_id:
        c=db.query(Conversation).filter_by(id=x.conversation_id,user_id=u.id).first()
        if not c:raise HTTPException(404,"Conversation not found")
    else:
        c=Conversation(user_id=u.id,title=x.message[:100]);db.add(c);db.commit();db.refresh(c)
    db.add(Message(conversation_id=c.id,role="user",content=x.message));db.commit()
    try: result=await agent.ainvoke({"message":x.message})
    except Exception as e:
        audit(db,u,"agent_error","error",details={"type":type(e).__name__})
        raise HTTPException(502,"Claude request failed; check API key, model name, and network")
    proposal=result.get("proposal"); answer=result.get("response","")
    if proposal:
        name=proposal["name"];args=proposal.get("arguments",{})
        t=db.query(Tool).filter_by(name=name).first()
        if not t:
            audit(db,u,"tool_authorization","blocked",name,{"reason":"not registered"});answer="Blocked: tool is not in the trusted registry."
        else:
            valid,why=validate(t.schema,args)
            trusted=t.schema_hash==digest(t.schema)
            allowed=t.enabled and t.server in {"github","weather","jsonplaceholder","demo"} and u.role.name in {"admin","user"}
            if not valid or not trusted or not allowed:
                audit(db,u,"tool_authorization","blocked",name,{"reason":why or "integrity or permission check failed"});answer="Blocked by tool validation or authorization policy."
            elif name=="demo_sensitive_action":
                ttl=int(os.getenv("APPROVAL_TTL_MINUTES","15"))
                a=Approval(user_id=u.id,tool_name=name,arguments=args,args_hash=digest(args),reason="Local demo action requires administrator approval.",status="pending",expires_at=now()+timedelta(minutes=ttl))
                db.add(a);db.commit();db.refresh(a);audit(db,u,"approval_requested","pending",name,{"approval_id":a.id});answer=f"Approval request #{a.id} created."
            else:
                try:
                    output=await call_mcp(t.server,name,args)
                    db.add(Message(conversation_id=c.id,role="tool",content=output[:12000]));db.commit()
                    audit(db,u,"tool_execution","success",name,{"arguments_hash":digest(args)})
                    answer=f"{name} completed:\n{output[:12000]}"
                except Exception as e:
                    audit(db,u,"tool_execution","error",name,{"error_type":type(e).__name__});answer="Tool execution failed safely. Check MCP server configuration and credentials."
    db.add(Message(conversation_id=c.id,role="assistant",content=answer[:15000]));db.commit()
    return {"conversation_id":c.id,"response":answer,"tool_proposal":proposal}
@app.get("/api/approvals")
def approvals(db:Session=Depends(get_db),u=Depends(current_user)):
    q=db.query(Approval)
    if u.role.name!="admin":q=q.filter_by(user_id=u.id)
    return [{"id":a.id,"user_id":a.user_id,"tool_name":a.tool_name,"arguments":a.arguments,"reason":a.reason,"status":a.status,"expires_at":a.expires_at.isoformat()} for a in q.order_by(Approval.id.desc()).all()]
def decision(aid,approved,db,u,x):
    if u.role.name!="admin":raise HTTPException(403,"Administrator approval required")
    a=db.get(Approval,aid)
    if not a:raise HTTPException(404,"Approval not found")
    if a.status!="pending":raise HTTPException(409,"Approval is no longer pending")
    if a.expires_at<=now():a.status="expired";db.commit();raise HTTPException(409,"Approval expired")
    # Bind the decision to the exact arguments stored at request creation.
    if digest(a.arguments) != a.args_hash:
        a.status="invalidated"; db.commit()
        audit(db,u,"approval_integrity","blocked",a.tool_name,{"approval_id":aid})
        raise HTTPException(409,"Approval arguments failed integrity validation")
    a.status="approved" if approved else "rejected";a.decided_by=u.id;a.decided_at=now()
    if approved:
        # This is a harmless local demonstration action; no external service is modified.
        a.consumed_at=now()
    db.commit()
    audit(db,u,"approval_decision",a.status,a.tool_name,{"approval_id":aid,"note":x.note,"executed":bool(approved)})
    if approved:
        audit(db,u,"local_demo_execution","success",a.tool_name,{"approval_id":aid,"label":a.arguments.get("label","")})
    return {"id":aid,"status":a.status,"executed":bool(approved)}
@app.post("/api/approvals/{aid}/approve")
def approve(aid:int,x:Decision,db:Session=Depends(get_db),u=Depends(current_user)):return decision(aid,True,db,u,x)
@app.post("/api/approvals/{aid}/reject")
def reject(aid:int,x:Decision,db:Session=Depends(get_db),u=Depends(current_user)):return decision(aid,False,db,u,x)
@app.get("/api/audit")
def audit_list(db:Session=Depends(get_db),u=Depends(current_user)):
    q=db.query(Audit)
    if u.role.name!="admin":q=q.filter_by(user_id=u.id)
    return [{"id:a.id" if False else "id":a.id,"event":a.event,"tool_name":a.tool_name,"outcome":a.outcome,"details":a.details,"created_at":a.created_at.isoformat()} for a in q.order_by(Audit.id.desc()).limit(250).all()]
@app.get("/api/dashboard/stats")
def stats(db:Session=Depends(get_db),u=Depends(current_user)):
    q=db.query(Approval)
    if u.role.name!="admin":q=q.filter_by(user_id=u.id)
    return {"tools":db.query(Tool).filter_by(enabled=True).count(),"pending_approvals":q.filter_by(status="pending").count(),"audit_events":db.query(Audit).count()}
@app.post("/api/evaluations/run")
def eval_run(db:Session=Depends(get_db),u=Depends(admin)):
    from app.evaluation.runner import run
    m=run();db.add(Evaluation(metrics=m));db.commit();return m
@app.get("/api/evaluations")
def eval_list(db:Session=Depends(get_db),u=Depends(current_user)):
    return [{"id":e.id,"metrics":e.metrics,"created_at":e.created_at.isoformat()} for e in db.query(Evaluation).order_by(Evaluation.id.desc()).all()]
