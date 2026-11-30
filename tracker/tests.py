
from django.contrib.auth import get_user_model
from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from .models import HealthLog

User = get_user_model()


class HealthLogEndpointTests(APITestCase):

    def setUp(self):
        self.patient = User.objects.create_user(
            username='testpatient',
            password='password123',
            role='PATIENT'
        )

        self.client.force_authenticate(user=self.patient)

        self.url = reverse('health-log-list')

    def test_patient_can_create_health_log_without_patient_field(self):
        """The patient should be assigned automatically from the logged-in user."""

        data = {
            'weight_kg': 75.5,
            'blood_pressure': '110/70',
            'fetal_kick_count': 12,
        }

        response = self.client.post(
            self.url,
            data,
            format='json'
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        self.assertEqual(
            HealthLog.objects.count(),
            1
        )

        health_log = HealthLog.objects.get()

        self.assertEqual(
            health_log.patient_id,
            self.patient.id
        )

        self.assertEqual(
            float(response.data['data']['weight_kg']),
            75.5
        )

        self.assertEqual(
            str(response.data['data']['patient']),
            str(self.patient.id)
        )

    def test_patient_does_not_need_to_submit_patient_id(self):
        """The backend should automatically assign the authenticated patient."""

        data = {
            'weight_kg': 68.0,
            'blood_pressure': '120/80',
            'fetal_kick_count': 8,
        }

        response = self.client.post(
            self.url,
            data,
            format='json'
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        health_log = HealthLog.objects.latest('recorded_at')

        self.assertEqual(
            health_log.patient,
            self.patient
        )
