"""Authenticated MTN transport; no automatic financial POST retry."""
import base64,json
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError,URLError
class ProviderError(Exception):pass
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def validate_base(base):
    try:u=urlsplit(base)
    except ValueError:raise ProviderError('Invalid provider configuration.') from None
    if u.scheme!='https' or u.hostname not in ('momoprod.mtn.com','momoapi.mtn.com','sandbox.momodeveloper.mtn.com') or u.netloc!=u.hostname or u.path not in ('','/') or u.query or u.fragment:
        raise ProviderError('Approved HTTPS MTN API host required.')
    return base.rstrip('/')
class MTNClient:
    def __init__(self,base,api_user,api_key,subscription,target='mtnuganda'):
        self.base=validate_base(base);self.user=api_user;self.key=api_key;self.subscription=subscription;self.target=target
        if (self.base=='https://sandbox.momodeveloper.mtn.com')!=(target=='sandbox'):raise ProviderError('Sandbox and production must be isolated.')
    def call(self,method,path,headers,body=None):
        try:
            req=Request(self.base+path,data=json.dumps(body).encode() if body is not None else (b'' if method=='POST' else None),method=method,headers=headers)
            with build_opener(NoRedirect()).open(req,timeout=8) as response:
                data=response.read(65537)
                if len(data)>65536:raise ProviderError('Provider response exceeded limit.')
                return response.status,json.loads(data) if data else {}
        except (HTTPError,URLError,TimeoutError,OSError,ValueError):
            raise ProviderError('Provider response uncertain. Check status; do not collect again.') from None
    def headers(self):
        auth=base64.b64encode((self.user+':'+self.key).encode()).decode()
        code,body=self.call('POST','/collection/token/',{'Authorization':'Basic '+auth,'Ocp-Apim-Subscription-Key':self.subscription})
        token=body.get('access_token') if isinstance(body,dict) else None
        if code!=200 or not isinstance(token,str) or not token or len(token)>8192:raise ProviderError('Provider authentication unavailable.')
        return {'Authorization':'Bearer '+token,'Ocp-Apim-Subscription-Key':self.subscription,'X-Target-Environment':self.target,'Content-Type':'application/json'}
    def request(self,reference,amount,payer,external_id):
        h=self.headers();h['X-Reference-Id']=str(reference)
        code,_=self.call('POST','/collection/v1_0/requesttopay',h,{'amount':str(amount),'currency':'EUR' if self.target=='sandbox' else 'UGX','externalId':str(external_id),'payer':{'partyIdType':'MSISDN','partyId':payer},'payerMessage':'Hotel POS payment','payeeNote':'Hotel POS payment'})
        if code!=202:raise ProviderError('Request acceptance uncertain.')
    def status(self,reference):
        code,body=self.call('GET','/collection/v1_0/requesttopay/'+str(reference),self.headers())
        if code!=200 or not isinstance(body,dict):raise ProviderError('Provider status unavailable.')
        return body
