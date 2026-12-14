from datetime import timedelta
import pytest
from django.utils import timezone
from apps.hospitality.models import HousekeepingTask,Room,Reservation
from .test_hospitality_api import operational_context

@pytest.mark.django_db
def test_housekeeping_assignment_rework_and_room_release(operational_context):
    c=operational_context
    sup,supervisor=c['staff']('Housekeeping Supervisor','hk-supervisor',c['a'])
    worker,cleaner=c['staff']('Housekeeper','hk-cleaner',c['a'])
    other,other_cleaner=c['staff']('Housekeeper','hk-other-cleaner',c['a'])
    remote,remote_sup=c['staff']('Housekeeping Supervisor','hk-remote',c['b'])
    remote_worker,remote_cleaner=c['staff']('Housekeeper','hk-remote-cleaner',c['b'])
    root='/api/v1/hospitality-housekeeping/'
    room=c['room_a'];today=timezone.localdate()
    room.housekeeping_status='clean';room.save(update_fields=['housekeeping_status'])
    booking=c['front'].post('/api/v1/hospitality-reservations/',dict(branch=str(c['a'].pk),room=str(room.pk),customer=str(c['guest'].pk),reference='HK-BOOKING',arrival_date=today.isoformat(),departure_date=(today+timedelta(days=2)).isoformat()),format='json')
    assert booking.status_code==201,booking.data
    checkin='/api/v1/hospitality-reservations/'+booking.data['id']+'/check-in/'
    def send(client,**payload):return client.post(root,dict(note='Verified operational note',**payload),format='json')
    assert c['bartender'].get(root).status_code==403
    assert worker.get(root).data['tasks']==[]
    assert send(worker,action='queue',room=str(room.pk)).status_code==403
    assert send(remote,action='queue',room=str(room.pk)).status_code==404
    created=send(sup,action='queue',room=str(room.pk),priority='urgent');assert created.status_code==201,created.data
    key=created.data['id']
    assert send(sup,action='queue',room=str(room.pk)).status_code==400
    assert send(sup,action='assign',task=key,employee=str(remote_cleaner.pk)).status_code==400
    assert send(remote,action='assign',task=key,employee=str(remote_cleaner.pk)).status_code==404
    assert send(sup,action='assign',task=key,employee=str(cleaner.pk),priority='urgent').status_code==200
    assert worker.get(root).data['tasks'][0]['id']==key
    assert other.get(root).data['tasks']==[]
    assert send(other,action='start',task=key).status_code==403
    assert send(worker,action='complete',task=key).status_code==400
    assert send(worker,action='start',task=key).status_code==200
    assert send(worker,action='complete',task=key).status_code==200
    room.refresh_from_db();assert room.housekeeping_status=='dirty'
    assert c['front'].post(checkin,{},format='json').status_code==400
    bypass=f'/api/v1/hospitality-rooms/{room.pk}/change-condition/'
    assert sup.post(bypass,dict(condition='clean',reason='Attempt to bypass task'),format='json').status_code==400
    assert send(sup,action='inspect',task=key,checklist={'bed_linen':True}).status_code==400
    assert send(sup,action='rework',task=key).data['rework_count']==1
    assert send(worker,action='start',task=key).status_code==200
    assert send(worker,action='complete',task=key).status_code==200
    checks={k:True for k in sup.get(root).data['checklist']}
    assert send(worker,action='inspect',task=key,checklist=checks).status_code==403
    assert send(sup,action='inspect',task=key,checklist=checks).status_code==200
    assert send(sup,action='inspect',task=key,checklist=checks).status_code==400
    room.refresh_from_db();assert room.housekeeping_status=='inspected'
    result=c['front'].post(checkin,{},format='json');assert result.status_code==200,result.data
    room.refresh_from_db();assert room.status=='occupied'
    task=HousekeepingTask.objects.get(pk=key);assert task.inspected_by==supervisor.user and task.rework_count==1
    assert not remote.get(root).data['tasks']
    assert sup.get(root).data['productivity'][0]['inspected_30d']+sup.get(root).data['productivity'][1]['inspected_30d']==1

@pytest.mark.django_db
def test_stayover_superseded_by_turnover(operational_context):
    c=operational_context;sup,supervisor=c['staff']('Housekeeping Supervisor','hk-move-supervisor',c['a'])
    manager,fom=c['staff']('Front Office Manager','hk-move-manager',c['a'])
    room=c['room_a'];today=timezone.localdate()
    room.status='occupied';room.housekeeping_status='clean';room.save(update_fields=['status','housekeeping_status'])
    target=Room.objects.create(branch=c['a'],room_type=c['rt_a'],number='202',housekeeping_status='inspected')
    booking=Reservation.objects.create(branch=c['a'],customer=c['guest'],room=room,reference='HK-MOVE',arrival_date=today,departure_date=today+timedelta(days=2),status='checked_in',checked_in_at=timezone.now(),checked_in_by=c['front_person'])
    root='/api/v1/hospitality-housekeeping/'
    row=sup.post(root,dict(action='queue',room=str(room.pk),note='Daily stayover cleaning'),format='json')
    assert row.status_code==201,row.data
    assert row.data['kind']=='stayover'
    from apps.hospitality.services import move_reservation_room
    move_reservation_room(fom.user,booking,target.pk,'Guest moved to alternate room')
    old=HousekeepingTask.objects.get(pk=row.data['id']);assert old.status=='cancelled'
    task=HousekeepingTask.objects.get(room=room,status='unassigned')
    assert task.kind=='turnover'
    room.refresh_from_db();assert room.status=='vacant' and room.housekeeping_status=='dirty'
