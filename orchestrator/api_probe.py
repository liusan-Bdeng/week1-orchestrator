"""Exercise E's real HTTP /chat with one actual image; prints no secrets/base64."""
import argparse, base64, json, urllib.request, urllib.error
from pathlib import Path
from .state import NODE_ORDER

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--url',default='http://127.0.0.1:8000');p.add_argument('--image',default='vision/testset/v_001.jpg');p.add_argument('--query',default='订单号 O20261125001，申请退换');p.add_argument('--task-id',default='c_w2_http_smoke');p.add_argument('--out',default='logs/api_probe.json');p.add_argument('--formal-cache',action='store_true');a=p.parse_args()
    img=Path(a.image);body={'task_id':a.task_id,'query':a.query,'image_name':img.name,'image_base64':base64.b64encode(img.read_bytes()).decode('ascii')}
    headers={'Content-Type':'application/json'}
    if a.formal_cache:headers['X-Eval-Mode']='real-cache'
    req=urllib.request.Request(a.url.rstrip('/')+'/chat',json.dumps(body,ensure_ascii=False).encode('utf-8'),headers=headers,method='POST')
    try:
        with urllib.request.urlopen(req,timeout=90) as f: status=f.status; result=json.loads(f.read())
    except urllib.error.HTTPError as e: status=e.code;result=json.loads(e.read())
    except OSError as e: print('连接失败:',type(e).__name__);return 2
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps({'http_status':status,'result':result},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    rows=result.get('trace',[]);print('HTTP',status,'decision',result.get('decision'),'error',result.get('error'),'hops',result.get('hops'),'model',result.get('model'));print('trace:',len(rows),'saved:',out)
    for row in rows: print(row.get('seq'),row.get('node'),row.get('status'),row.get('duration_ms'),'ms')
    good=status==200 and [r.get('seq') for r in rows]==list(range(1,6)) and [r.get('node') for r in rows]==list(NODE_ORDER) and not result.get('error')
    return 0 if good else 1
if __name__=='__main__': raise SystemExit(main())
