
from django.db import transaction
from django.db.models import Q
from django.contrib.auth import get_user_model

from rest_framework import viewsets, generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import Appointment, StaffNote, AuditTrail
from .serializers import (
    AppointmentSerializer,
    StaffNoteSerializer,
    AuditTrailSerializer,
    UserSerializer,
)


User = get_user_model()

PRIMARY_ROLES = ['DOCTOR', 'PEDIATRICIAN', 'NURSE']

SPECIALIST_ROLES = [
    'MIDWIFE',
    'NUTRITIONIST',
    'LAB_TECHNICIAN',
    'THERAPIST',
]

ALL_STAFF_ROLES = PRIMARY_ROLES + SPECIALIST_ROLES


def is_approved_staff(user):
    return (
        user.is_authenticated
        and user.role in ALL_STAFF_ROLES
        and user.is_approved
    )


def can_access_patient(user, patient, appointment=None):
    """Check whether a user may access a patient's clinical records."""

    if user.role == 'ADMIN':
        return True

    if not is_approved_staff(user):
        return False

    if user.role in PRIMARY_ROLES:
        if patient.assigned_staff_id == user.id:
            return True

        return (
            appointment is not None
            and appointment.patient_id == patient.id
            and appointment.status == 'REQUESTED'
            and patient.assigned_staff_id is None
        )

    if user.role in SPECIALIST_ROLES:
        return Appointment.objects.filter(
            patient=patient,
            referred_to=user,
        ).exists()

    return False


class SuccessMessageViewSetMixin:

    create_success_message = 'Created successfully'
    update_success_message = 'Updated successfully'
    delete_success_message = 'Deleted successfully'

    def _wrap(self, response, message):
        if response.status_code in [200, 201, 204]:
            payload = {'message': message}

            if response.data is not None:
                payload['data'] = response.data

            return Response(payload, status=response.status_code)

        return response

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        return self._wrap(response, 'Retrieved successfully')

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        return self._wrap(response, 'Retrieved successfully')

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        return self._wrap(response, self.create_success_message)

    def update(self, request, *args, **kwargs):
        response = super().update(request, *args, **kwargs)
        return self._wrap(response, self.update_success_message)

    def partial_update(self, request, *args, **kwargs):
        response = super().partial_update(request, *args, **kwargs)
        return self._wrap(response, self.update_success_message)

    def destroy(self, request, *args, **kwargs):
        self.perform_destroy(self.get_object())

        return Response(
            {'message': self.delete_success_message},
            status=status.HTTP_200_OK,
        )


class AppointmentViewSet(
    SuccessMessageViewSetMixin,
    viewsets.ModelViewSet,
):

    serializer_class = AppointmentSerializer
    permission_classes = [IsAuthenticated]

    create_success_message = (
        'Appointment requested successfully. Awaiting staff confirmation.'
    )

    def get_queryset(self):
        user = self.request.user

        if user.role == 'ADMIN':
            return Appointment.objects.all()

        if user.role == 'PATIENT':
            return Appointment.objects.filter(patient=user)

        if not is_approved_staff(user):
            return Appointment.objects.none()

        if user.role in PRIMARY_ROLES:
            return Appointment.objects.filter(
                Q(patient__assigned_staff=user)
                | Q(doctor=user)
                | Q(
                    patient__assigned_staff__isnull=True,
                    status='REQUESTED',
                )
            ).distinct()

        if user.role in SPECIALIST_ROLES:
            return Appointment.objects.filter(referred_to=user)

        return Appointment.objects.none()

    def perform_create(self, serializer):
        user = self.request.user

        if user.role == 'PATIENT':
            appointment = serializer.save(
                patient=user,
                doctor=None,
                status='REQUESTED',
            )

            AuditTrail.objects.create(
                user=user,
                user_role=user.role,
                action='APPOINTMENT_REQUESTED',
                patient=user,
                description=(
                    f'Patient requested appointment: {appointment.reason}'
                ),
            )
            return

        if user.role != 'ADMIN' and not (
            user.role in PRIMARY_ROLES and user.is_approved
        ):
            raise PermissionDenied(
                'You are not authorized to create appointments.'
            )

        patient = serializer.validated_data.get('patient')

        if not patient or patient.role != 'PATIENT':
            raise ValidationError({
                'patient': 'A valid patient must be selected.'
            })

        if user.role in PRIMARY_ROLES:
            if patient.assigned_staff_id not in [None, user.id]:
                raise PermissionDenied(
                    'This patient is assigned to another staff member.'
                )

            patient.assigned_staff = user
            patient.save(update_fields=['assigned_staff'])

        appointment = serializer.save(
            patient=patient,
            doctor=user if user.role in PRIMARY_ROLES else None,
            status='SCHEDULED',
        )

        AuditTrail.objects.create(
            user=user,
            user_role=user.role,
            action='APPOINTMENT_SCHEDULED',
            patient=patient,
            description=f'Appointment scheduled: {appointment.reason}',
        )

    def _validate_update_request(self, request):
        user = request.user

        if user.role == 'PATIENT':
            raise PermissionDenied(
                'Patients cannot directly modify appointment details.'
            )

        if user.role != 'ADMIN' and not is_approved_staff(user):
            raise PermissionDenied('Your account is not approved.')

        if 'patient' in request.data:
            raise ValidationError({
                'patient': 'Appointment ownership cannot be changed here.'
            })

        new_status = request.data.get('status')

        if new_status is not None:
            valid_statuses = [
                choice[0] for choice in Appointment.STATUS_CHOICES
            ]

            if new_status not in valid_statuses:
                raise ValidationError({
                    'status': 'Invalid appointment status.'
                })

            if new_status == 'LOCKED':
                raise ValidationError({
                    'status': 'Use the case-lock endpoint instead.'
                })

            if user.role != 'ADMIN' and new_status not in [
                'SCHEDULED',
                'COMPLETED',
                'REVIEWED',
            ]:
                raise PermissionDenied(
                    'You are not authorized to set this appointment status.'
                )

        return new_status

    def _record_status_change(
        self, user, appointment, old_status, new_status
    ):
        if not new_status or new_status == old_status:
            return

        action_map = {
            'SCHEDULED': 'APPOINTMENT_SCHEDULED',
            'COMPLETED': 'APPOINTMENT_COMPLETED',
            'REVIEWED': 'APPOINTMENT_REVIEWED',
        }

        action = action_map.get(new_status)

        if action:
            AuditTrail.objects.create(
                user=user,
                user_role=user.role,
                action=action,
                patient=appointment.patient,
                description=(
                    f'Appointment status changed from '
                    f'{old_status} to {new_status}'
                ),
            )

    def partial_update(self, request, *args, **kwargs):
        kwargs['partial'] = True
        return self.update(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        appointment = self.get_object()
        old_status = appointment.status

        new_status = self._validate_update_request(request)

        response = super().update(request, *args, **kwargs)

        self._record_status_change(
            request.user,
            appointment,
            old_status,
            new_status,
        )

        return response


class ReferAppointmentView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        user = request.user

        if user.role != 'ADMIN' and not is_approved_staff(user):
            raise PermissionDenied(
                'Only approved staff can refer appointments.'
            )

        try:
            appointment = Appointment.objects.get(pk=pk)
        except Appointment.DoesNotExist:
            return Response(
                {'message': 'Appointment not found'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not can_access_patient(
            user, appointment.patient, appointment
        ):
            raise PermissionDenied(
                'You are not authorized to refer this appointment.'
            )

        referred_to_id = request.data.get('referred_to')

        if not referred_to_id:
            return Response(
                {'message': 'referred_to field is required'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            referred_to_user = User.objects.get(
                id=referred_to_id,
                role__in=ALL_STAFF_ROLES,
                is_approved=True,
            )
        except (User.DoesNotExist, ValueError, TypeError):
            return Response(
                {'message': 'Approved staff member not found'},
                status=status.HTTP_404_NOT_FOUND,
            )

        role_status_map = {
            'DOCTOR': 'NEEDS_DOCTOR_ATTENTION',
            'PEDIATRICIAN': 'NEEDS_DOCTOR_ATTENTION',
            'NURSE': 'NEEDS_DOCTOR_ATTENTION',
            'MIDWIFE': 'NEEDS_MIDWIFE_ATTENTION',
            'NUTRITIONIST': 'NEEDS_NUTRITIONIST_ATTENTION',
            'LAB_TECHNICIAN': 'NEEDS_LAB_ATTENTION',
            'THERAPIST': 'NEEDS_THERAPIST_ATTENTION',
        }

        appointment.referred_by = user
        appointment.referred_to = referred_to_user
        appointment.is_locked = False
        appointment.locked_by = None
        appointment.status = role_status_map[referred_to_user.role]
        appointment.save()

        AuditTrail.objects.create(
            user=user,
            user_role=user.role,
            action='CASE_REFERRED',
            patient=appointment.patient,
            description=f'Referred to {referred_to_user.username}',
        )

        return Response(
            {
                'message': (
                    f'Appointment referred to '
                    f'{referred_to_user.username} successfully.'
                )
            },
            status=status.HTTP_200_OK,
        )


class LockAppointmentView(APIView):

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        user = request.user

        if user.role != 'ADMIN' and not (
            user.role in PRIMARY_ROLES and user.is_approved
        ):
            raise PermissionDenied(
                'Only approved primary staff can take a case.'
            )

        try:
            with transaction.atomic():

                appointment = Appointment.objects.select_for_update().get(
                    pk=pk
                )

                patient = User.objects.select_for_update().get(
                    pk=appointment.patient_id
                )

                if patient.role != 'PATIENT':
                    raise ValidationError(
                        'This appointment does not belong to a patient.'
                    )

                if (
                    user.role in PRIMARY_ROLES
                    and patient.assigned_staff_id not in [None, user.id]
                ):
                    raise PermissionDenied(
                        'This patient has already been assigned to another staff member.'
                    )

                if appointment.status in ['COMPLETED', 'REVIEWED']:
                    raise ValidationError(
                        'This appointment has already been completed.'
                    )

                if user.role in PRIMARY_ROLES:
                    patient.assigned_staff = user
                    patient.save(update_fields=['assigned_staff'])
                    appointment.doctor = user

                appointment.is_locked = True
                appointment.locked_by = user
                appointment.status = 'LOCKED'
                appointment.save()

                AuditTrail.objects.create(
                    user=user,
                    user_role=user.role,
                    action='CASE_LOCKED',
                    patient=patient,
                    description=f'Case taken by {user.username}',
                )

        except Appointment.DoesNotExist:
            return Response(
                {'message': 'Appointment not found'},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(
            {'message': 'Case taken successfully.'},
            status=status.HTTP_200_OK,
        )


class StaffListView(generics.ListAPIView):

    permission_classes = [IsAuthenticated]
    serializer_class = UserSerializer

    def get_queryset(self):
        user = self.request.user

        if user.role != 'ADMIN' and not is_approved_staff(user):
            return User.objects.none()

        return User.objects.filter(
            role__in=ALL_STAFF_ROLES,
            is_approved=True,
        ).order_by('username')

    def list(self, request, *args, **kwargs):
        serializer = self.get_serializer(
            self.get_queryset(),
            many=True,
        )

        return Response({
            'message': 'Staff members retrieved successfully',
            'data': serializer.data,
        })


class StaffNoteViewSet(
    SuccessMessageViewSetMixin,
    viewsets.ModelViewSet,
):

    serializer_class = StaffNoteSerializer
    permission_classes = [IsAuthenticated]

    create_success_message = 'Note added successfully'

    def get_queryset(self):
        user = self.request.user

        if user.role == 'ADMIN':
            return StaffNote.objects.all()

        if not is_approved_staff(user):
            return StaffNote.objects.none()

        if user.role in PRIMARY_ROLES:
            return StaffNote.objects.filter(
                patient__assigned_staff=user
            )

        return StaffNote.objects.filter(
            appointment__referred_to=user
        ).distinct()

    def perform_create(self, serializer):
        user = self.request.user

        if not is_approved_staff(user):
            raise PermissionDenied(
                'Only approved staff can create clinical notes.'
            )

        patient = serializer.validated_data.get('patient')
        appointment = serializer.validated_data.get('appointment')

        if not patient or patient.role != 'PATIENT':
            raise ValidationError({
                'patient': 'A valid patient is required.'
            })

        if not can_access_patient(user, patient, appointment):
            raise PermissionDenied(
                'You are not authorized to write notes for this patient.'
            )

        if appointment and appointment.patient_id != patient.id:
            raise ValidationError({
                'appointment': 'This appointment belongs to another patient.'
            })

        if appointment and user.role != 'ADMIN':
            allowed_appointment_ids = AppointmentViewSet(
                request=self.request
            ).get_queryset().values_list('id', flat=True)

            if not allowed_appointment_ids.filter(
                id=appointment.id
            ).exists():
                raise PermissionDenied(
                    'You cannot attach a note to this appointment.'
                )

        serializer.save(author=user)

        AuditTrail.objects.create(
            user=user,
            user_role=user.role,
            action='NOTE_ADDED',
            patient=patient,
            description='Staff note added',
        )


class AuditTrailListView(generics.ListAPIView):

    serializer_class = AuditTrailSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user

        if user.role == 'ADMIN':
            return AuditTrail.objects.all()

        if user.role == 'PATIENT':
            return AuditTrail.objects.filter(patient=user)

        if not is_approved_staff(user):
            return AuditTrail.objects.none()

        if user.role in PRIMARY_ROLES:
            return AuditTrail.objects.filter(
                patient__assigned_staff=user
            )

        return AuditTrail.objects.filter(
            patient__appointments__referred_to=user
        ).distinct()


class StaffPatientListView(generics.ListAPIView):

    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user

        if user.role == 'ADMIN':
            return User.objects.filter(role='PATIENT')

        if not is_approved_staff(user):
            return User.objects.none()

        if user.role in PRIMARY_ROLES:
            return User.objects.filter(
                Q(assigned_staff=user)
                | Q(assigned_staff__isnull=True),
                role='PATIENT',
            ).distinct().order_by('username')

        return User.objects.filter(
            role='PATIENT',
            appointments__referred_to=user,
        ).distinct().order_by('username')

    def list(self, request, *args, **kwargs):
        patients = self.get_queryset().values(
            'id',
            'username',
            'email',
        )

        return Response({
            'message': 'Patients retrieved successfully',
            'data': list(patients),
        })
