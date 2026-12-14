"""Room cleaning and independent inspection; no stock or financial posting."""
from datetime import timedelta
from django.db import transaction
from django.db.models import Q,Count
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied,ValidationError,NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.departments.models import Branch
from apps.employees.models import Employee
from .models import Room,HousekeepingTask,Reservation
from .services import assigned_employee
ACTIVE=('unassigned','assigned','in_progress','awaiting_inspection')
SUPERVISOR='Housekeeping Supervisor'
WORKER='Housekeeper'
READ_ROLES=(SUPERVISOR,WORKER,'Front Office Manager','Receptionist','General Manager')
CHECKLIST=('bed_linen','bathroom','surfaces_floors','amenities','waste_removed')
def has_active(room):
    return HousekeepingTask.objects.filter(room=room,status__in=ACTIVE).exists()
def require_ready(room):
    if has_active(room):raise ValidationError('Room has an unfinished housekeeping assignment; independent inspection required.')
def event(user,action,note,**extra):
    return dict(actor=str(user.pk),action=action,note=note,at=timezone.now().isoformat(),**extra)
def turnover(room,user,reason):
    """Called under the same branch/room locks as departure or room move."""
    for task in HousekeepingTask.objects.select_for_update().filter(room=room,status__in=ACTIVE):
        task.status='cancelled';task.history=[*task.history,event(user,'superseded',reason)]
        task.save(update_fields=['status','history','updated_at'])
    return HousekeepingTask.objects.create(room=room,kind='turnover',created_by=user,history=[event(user,'queued',reason)])
def cancel_for_maintenance(room,user,reason):
    for task in HousekeepingTask.objects.select_for_update().filter(room=room,status__in=ACTIVE):
        task.status='cancelled';task.history=[*task.history,event(user,'out_of_order',reason)]
        task.save(update_fields=['status','history','updated_at'])
def roster(branch):
    return Employee.objects.filter(branch_id=branch,is_active=True,user__is_active=True,user__groups__name=WORKER).select_related('user').distinct()
def label(emp):
    return emp.user.get_full_name() or emp.user.username
def data(t):
    return dict(id=str(t.pk),room=str(t.room_id),number=t.room.number,floor=t.room.floor,kind=t.kind,priority=t.priority,status=t.status,
        assigned_to=str(t.assigned_to_id or ''),assignee=label(t.assigned_to) if t.assigned_to_id else '',created_at=t.created_at.isoformat(),
        started_at=t.started_at.isoformat() if t.started_at else None,completed_at=t.completed_at.isoformat() if t.completed_at else None,
        inspected_at=t.inspected_at.isoformat() if t.inspected_at else None,rework_count=t.rework_count,history=t.history)
def scope(request):
    if request.user.is_superuser:raise PermissionDenied('Assigned operational role required.')
    roles=set(request.user.groups.values_list('name',flat=True))
    if not roles.intersection(READ_ROLES):raise PermissionDenied('Housekeeping access required.')
    return assigned_employee(request.user),roles
class TaskInput(serializers.Serializer):
    action=serializers.ChoiceField(choices=('queue','assign','start','complete','inspect','rework'))
    room=serializers.UUIDField(required=False)
    task=serializers.UUIDField(required=False)
    employee=serializers.UUIDField(required=False)
    priority=serializers.ChoiceField(choices=('normal','urgent'),default='normal')
    note=serializers.CharField(min_length=8,max_length=250)
    checklist=serializers.DictField(child=serializers.BooleanField(),required=False)
def ready_room(room,kind):
    expected='vacant' if kind=='turnover' else 'occupied'
    if not room.is_active or room.status!=expected:raise ValidationError('Room occupancy changed or room is unavailable.')
def set_condition(room,value):
    room.housekeeping_status=value;room.save(update_fields=['housekeeping_status','updated_at'])
class HousekeepingCentre(APIView):
    permission_classes=[IsAuthenticated]
    def get(self,request):
        emp,roles=scope(request);branch=emp.branch_id
        q=HousekeepingTask.objects.filter(room__branch_id=branch)
        rooms=Room.objects.filter(branch_id=branch,is_active=True)
        worker=WORKER in roles and SUPERVISOR not in roles
        if worker:
            q=q.filter(assigned_to=emp);rooms=rooms.filter(pk__in=q.filter(status__in=ACTIVE).values('room_id'))
        recent=timezone.now()-timedelta(days=30)
        visible=q.filter(Q(status__in=ACTIVE)|Q(updated_at__gte=recent)).select_related('room','assigned_to__user').order_by('-created_at','pk')
        active=q.filter(status__in=ACTIVE)
        active_rooms=set(active.values_list('room_id',flat=True))
        employees=list(roster(branch)) if SUPERVISOR in roles else []
        metrics=[]
        for e in employees:
            assigned=q.filter(assigned_to=e)
            metrics.append(dict(id=str(e.pk),name=label(e),active=assigned.filter(status__in=ACTIVE).count(),inspected_30d=assigned.filter(status='inspected',inspected_at__gte=recent).count(),rework_30d=sum(assigned.filter(updated_at__gte=recent).values_list('rework_count',flat=True))))
        from .models import MaintenanceWorkOrder
        maintenance=set(MaintenanceWorkOrder.objects.filter(branch_id=branch,priority='critical',status__in=('reported','assigned','in_progress','awaiting_verification'),room__isnull=False).values_list('room_id',flat=True))
        rows=[dict(id=str(r.pk),number=r.number,floor=r.floor,status=r.status,condition=r.housekeeping_status,active_task=r.pk in active_rooms,maintenance_hold=r.pk in maintenance,ready=r.status=='vacant' and r.housekeeping_status in ('clean','inspected') and r.pk not in active_rooms and r.pk not in maintenance) for r in rooms.order_by('number')]
        response=Response(dict(rooms=rows,tasks=[data(t) for t in visible[:500]],task_count=visible.count(),counts={**{k:active.filter(status=k).count() for k in ACTIVE},'inspected_30d':q.filter(status='inspected',inspected_at__gte=recent).count()},staff=[dict(id=str(e.pk),name=label(e)) for e in employees],productivity=metrics,checklist=list(CHECKLIST)))
        response['Cache-Control']='no-store';return response
    @transaction.atomic
    def post(self,request):
        emp,roles=scope(request);branch=emp.branch_id
        form=TaskInput(data=request.data);form.is_valid(raise_exception=True);v=form.validated_data
        action=v['action'];note=v['note']
        if action in ('queue','assign','inspect','rework') and SUPERVISOR not in roles:raise PermissionDenied('Housekeeping Supervisor required.')
        if action in ('start','complete') and WORKER not in roles:raise PermissionDenied('Assigned housekeeper required.')
        Branch.objects.select_for_update().get(pk=branch)
        if action=='queue':
            room=Room.objects.select_for_update().filter(pk=v.get('room'),branch_id=branch,is_active=True).first()
            if not room:raise NotFound('Room not found at this property.')
            if room.status not in ('vacant','occupied'):raise ValidationError('Room is out of service.')
            if has_active(room):raise ValidationError('Room already has an active task.')
            kind='turnover' if room.status=='vacant' else 'stayover'
            set_condition(room,'dirty')
            t=HousekeepingTask.objects.create(room=room,kind=kind,priority=v['priority'],created_by=request.user,history=[event(request.user,'queued',note)])
            return Response(data(t),status=201)
        t=HousekeepingTask.objects.select_for_update().filter(pk=v.get('task'),room__branch_id=branch).first()
        if not t:raise NotFound('Task not found at this property.')
        room=Room.objects.select_for_update().get(pk=t.room_id)
        ready_room(room,t.kind)
        if action=='assign':
            if t.status not in ('unassigned','assigned','in_progress'):raise ValidationError('Task cannot be reassigned at this stage.')
            worker=roster(branch).filter(pk=v.get('employee')).first()
            if not worker:raise ValidationError('Select an active housekeeper from this property.')
            old=str(t.assigned_to_id or '')
            t.assigned_to=worker;t.status='assigned';t.priority=v['priority'];t.started_at=None;t.completed_at=None
            t.history=[*t.history,event(request.user,'assigned',note,previous=old,assignee=str(worker.pk))]
        elif action in ('start','complete'):
            if t.assigned_to_id!=emp.pk:raise PermissionDenied('Only the assigned housekeeper can update this task.')
            if action=='start':
                if t.status!='assigned':raise ValidationError('Task must be assigned before starting.')
                t.status='in_progress';t.started_at=timezone.now()
            else:
                if t.status!='in_progress':raise ValidationError('Start the task before completing it.')
                if room.housekeeping_status!='dirty':raise ValidationError('Room condition changed; supervisor review required.')
                t.status='awaiting_inspection';t.completed_at=timezone.now()
                # Keep dirty until independent inspection; no check-in bypass.
            t.history=[*t.history,event(request.user,action,note)]
        else:
            if t.status!='awaiting_inspection':raise ValidationError('Only completed cleaning can be inspected.')
            if t.assigned_to_id==emp.pk:raise PermissionDenied('Inspector must be independent of the assigned cleaner.')
            if action=='inspect':
                checklist=v.get('checklist',{})
                if set(checklist)!=set(CHECKLIST) or not all(checklist.values()):raise ValidationError('Every inspection checkpoint must pass.')
                t.status='inspected';t.inspected_at=timezone.now();t.inspected_by=request.user
                set_condition(room,'inspected')
                t.history=[*t.history,event(request.user,'inspected',note,checklist=checklist)]
            else:
                t.status='assigned';t.rework_count+=1;t.started_at=None;t.completed_at=None
                set_condition(room,'dirty')
                t.history=[*t.history,event(request.user,'rework',note)]
        t.save()
        return Response(data(t))
