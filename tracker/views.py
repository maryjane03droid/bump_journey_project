
from rest_framework import viewsets, status
from rest_framework.permissions import IsAuthenticated, BasePermission
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .models import PregnancyProfile, HealthLog
from .serializers import PregnancyProfileSerializer, HealthLogSerializer
from accounts.models import User
from staff.models import AuditTrail


class TrackerAccessPermission(BasePermission):
    """
    Allow patients, approved staff, and admins to access tracker endpoints.
    """

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if user.role == 'ADMIN':
            return True

        if user.role == 'PATIENT':
            return True

        if user.is_any_staff:
            return user.is_approved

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
        super().destroy(request, *args, **kwargs)

        return Response(
            {'message': self.delete_success_message},
            status=status.HTTP_200_OK
        )


class BaseTrackerViewSet(SuccessMessageViewSetMixin, viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, TrackerAccessPermission]

    def get_patient_for_create(self, serializer):
        user = self.request.user

        if user.role == 'PATIENT':
            return user

        patient = serializer.validated_data.get('patient')

        if not patient:
            raise ValidationError({
                'patient': 'A patient must be selected.'
            })

        if user.role == 'ADMIN':
            return patient

        if user.is_any_staff and user.is_approved:
            if patient.assigned_staff_id != user.id:
                raise PermissionDenied(
                    'You can only manage patients assigned to you.'
                )

            return patient

        raise PermissionDenied('You are not allowed to create this record.')

    def get_queryset_for_user(self, queryset):
        user = self.request.user

        if user.role == 'ADMIN':
            return queryset

        if user.role == 'PATIENT':
            return queryset.filter(patient=user)

        if user.is_any_staff and user.is_approved:
            return queryset.filter(patient__assigned_staff=user)

        return queryset.none()


class PregnancyProfileViewSet(BaseTrackerViewSet):
    serializer_class = PregnancyProfileSerializer

    create_success_message = 'Profile created successfully'
    update_success_message = 'Profile updated successfully'

    def get_queryset(self):
        return self.get_queryset_for_user(
            PregnancyProfile.objects.select_related('patient')
        )

    def perform_create(self, serializer):
        patient = self.get_patient_for_create(serializer)
        serializer.save(patient=patient)

        AuditTrail.objects.create(
            user=self.request.user,
            user_role=self.request.user.role,
            action='PROFILE_CREATED',
            patient=patient,
            description='Pregnancy profile created'
        )

    def perform_update(self, serializer):
        profile = self.get_object()
        patient = profile.patient

        # Preserve the original patient ownership.
        serializer.save(patient=patient)

        AuditTrail.objects.create(
            user=self.request.user,
            user_role=self.request.user.role,
            action='PROFILE_UPDATED',
            patient=patient,
            description='Pregnancy profile updated'
        )


class HealthLogViewSet(BaseTrackerViewSet):
    serializer_class = HealthLogSerializer

    create_success_message = 'Vitals recorded successfully'
    update_success_message = 'Vitals updated successfully'
    delete_success_message = 'Vitals deleted successfully'

    def get_queryset(self):
        return self.get_queryset_for_user(
            HealthLog.objects.select_related('patient')
        )

    def perform_create(self, serializer):
        patient = self.get_patient_for_create(serializer)
        serializer.save(patient=patient)

        AuditTrail.objects.create(
            user=self.request.user,
            user_role=self.request.user.role,
            action='VITALS_ADDED',
            patient=patient,
            description='Health log created'
        )

    def perform_update(self, serializer):
        health_log = self.get_object()
        patient = health_log.patient

        # Preserve the original patient ownership.
        serializer.save(patient=patient)

        AuditTrail.objects.create(
            user=self.request.user,
            user_role=self.request.user.role,
            action='VITALS_UPDATED',
            patient=patient,
            description='Health log updated'
        )

    def perform_destroy(self, instance):
        patient = instance.patient

        AuditTrail.objects.create(
            user=self.request.user,
            user_role=self.request.user.role,
            action='VITALS_DELETED',
            patient=patient,
            description='Health log deleted'
        )

        instance.delete()
