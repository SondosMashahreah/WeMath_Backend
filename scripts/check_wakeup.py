"""Run once after an independently verified idle interval. Does not keep Render awake."""
import json
from time import perf_counter
from urllib.request import urlopen
from urllib.error import HTTPError,URLError


def check(endpoint):
    start=perf_counter()
    try:
        with urlopen('https://wemath-backend.onrender.com/api/'+endpoint,timeout=120) as r:
            success=r.status==200 and json.load(r).get('success') is True
            status=r.status
    except (HTTPError,URLError,TimeoutError,ValueError,AttributeError) as error:
        success=False
        status=getattr(error,'code',type(error).__name__)
    print(endpoint,status,round(perf_counter()-start,2),'seconds', 'OK' if success else 'FAILED')
    return success


if __name__=='__main__':
    results=[check(key) for key in ['health','db-health','health']]
    raise SystemExit(0 if all(results) else 1)
