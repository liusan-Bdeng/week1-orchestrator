"""A's actual CSV snapshot: deterministic diagnostics, never a Neo4j substitute."""
import csv
from copy import deepcopy
from datetime import date
from pathlib import Path
from .contracts import Retrieval
from .graph_tool import EMPTY, validate_a_path
from ..errors import ToolFailure

SLUGS = {'裂痕':'crack','污渍':'stain','缺件':'missing','包装破损':'package','无明显破损':'none'}


def read_rows(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def index(rows, key):
    result = {}
    for row in rows:
        value = row[key]
        if not value or value in result:
            raise ValueError(f'空或重复 ID: {key}')
        result[value] = row
    return result


class ASeedOrderTool:
    """Preserve A's five order fields; derive category and days from explicit date."""
    def __init__(self, orders, products, as_of):
        self.orders = index(read_rows(orders), 'order_id')
        self.products = index(read_rows(products), 'product_id')
        self.as_of = date.fromisoformat(as_of)

    def resolve_product(self, order_id):
        row = self.orders.get(order_id)
        return row['product_id'] if row and row['product_id'] in self.products else None

    def __call__(self, order_id):
        row = self.orders.get(order_id)
        if not row or row['status'] != '已签收':
            return None
        product = self.products.get(row['product_id'])
        if not product:
            return None
        days = (self.as_of - date.fromisoformat(row['signed_date'])).days
        if days < 0:
            return None
        return {**{k:row[k] for k in ('order_id','product_id','signed_date','buyer_id','status')},
                'category_id':product['category_id'], 'signed_days':days,
                'as_of_date':self.as_of.isoformat()}


class ASeedGraphTool:
    """Local reference implementation of A's q1/q2/q3 semantics for diagnostics."""
    def __init__(self, seed_dir):
        root=Path(seed_dir)
        self.products=index(read_rows(root/'products.csv'),'product_id')
        self.categories=index(read_rows(root/'categories.csv'),'category_id')
        self.rules=index(read_rows(root/'rules.csv'),'rule_id')
        self.windows=index(read_rows(root/'windows.csv'),'rule_id')
        self.standards=read_rows(root/'standards.csv')

    def _rows(self, product_id, damage_type, template):
        p=self.products.get(product_id)
        if not p or p['category_id'] not in self.categories:
            return []
        result=[]
        for r in sorted(self.rules.values(),key=lambda r:r['rule_id']):
            rid=r['rule_id']; w=self.windows.get(rid)
            if r['category_id'] != p['category_id'] or not w:
                continue
            base={'path_nodes':[f'Product:{product_id}',f"Category:{p['category_id']}",f'Rule:{rid}',f'Window:W_{rid}'],
                  'path_rels':['BelongsTo','AppliesTo','HasWindow'],'hops':3,'rule_ids':[rid]}
            standards=sorted((s for s in self.standards if s['rule_id']==rid and (damage_type is None or s['damage_type']==damage_type)),key=lambda s:s['damage_type'])
            if template==1 or (template==3 and not standards):
                result.append(base)
            elif template in (2,3):
                for s in standards:
                    result.append({**base,'path_nodes':base['path_nodes']+[f"Standard:S_{rid}_{SLUGS[s['damage_type']]}"],
                                   'path_rels':base['path_rels']+['HasStandard'],'hops':4})
        return result

    def __call__(self, *,product_id,damage_type=None):
        from .graph_tool import select_a_path
        batches={i:self._rows(product_id,damage_type,i) for i in (1,2,3)}
        path=select_a_path(batches,product_id)
        return Retrieval(path,{'source':'a-seed-csv','params':{'product_id':product_id,'damage_type':damage_type},
                               'simulated_templates':{f'q_rule_{i}':rows for i,rows in batches.items()}})

    def lookup_rule_details(self, *,product_id,path):
        if not validate_a_path(path,product_id) or path['hops']==0:
            return None
        matches=[r for r in self._rows(product_id,None,3) if r==path]
        if path['hops']==3:
            matches=[r for r in self._rows(product_id,None,1) if r==path]
        if len(matches)!=1:
            return None
        rid=path['rule_ids'][0]; r=self.rules[rid]; w=self.windows[rid]
        nodes=[{'label':'Rule','properties':{**r,'priority':int(r['priority'])}},
               {'label':'Window','properties':{**w,'window_id':f'W_{rid}','days':int(w['days'])}}]
        if path['hops']==4:
            for s in self.standards:
                if s['rule_id']==rid and f"Standard:S_{rid}_{SLUGS[s['damage_type']]}"==path['path_nodes'][-1]:
                    nodes.append({'label':'Standard','properties':{**s,'standard_id':path['path_nodes'][-1].split(':',1)[1], 'is_non_human':s['is_non_human'].lower()=='true'}})
        return {'path':deepcopy(path),'path_nodes':nodes,'evidence_source':'a-seed-csv'}
