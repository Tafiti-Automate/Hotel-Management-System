from unittest.mock import patch
from uuid import uuid4
from decimal import Decimal
import pytest
from apps.hospitality.momo_client import MTNClient,ProviderError

def test_momo_transport_token_request_status_contract():
    client=MTNClient('https://momoprod.mtn.com','api-user','api-key','subscription')
    ref=uuid4()
    with patch.object(client,'call',side_effect=[(200,{'access_token':'token'}),(202,{}),(200,{'access_token':'token'}),(200,{'status':'PENDING'})]) as call:
        client.request(ref,Decimal('1000.00'),'256772123456',ref)
        assert call.call_args_list[0].args[1]=='/collection/token/'
        method,path,headers,body=call.call_args_list[1].args
        assert method=='POST' and path=='/collection/v1_0/requesttopay'
        assert headers['X-Reference-Id']==str(ref) and headers['X-Target-Environment']=='mtnuganda'
        assert body['currency']=='UGX' and body['amount']=='1000.00' and body['externalId']==str(ref)
        assert client.status(ref)=={'status':'PENDING'}
        assert call.call_args_list[-1].args[1].endswith(str(ref))

def test_momo_sandbox_isolation_and_no_retry():
    with pytest.raises(ProviderError):MTNClient('https://example.com','a','b','c')
    with pytest.raises(ProviderError):MTNClient('https://sandbox.momodeveloper.mtn.com','a','b','c')
    client=MTNClient('https://sandbox.momodeveloper.mtn.com','a','b','c',target='sandbox')
    with patch.object(client,'call',side_effect=[(200,{'access_token':'token'}),ProviderError('timeout')]) as call:
        with pytest.raises(ProviderError):client.request(uuid4(),Decimal('1000.00'),'46733123450',uuid4())
        assert call.call_count==2
