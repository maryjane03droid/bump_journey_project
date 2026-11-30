
from django.contrib.auth import get_user_model
from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

from .models import Appointment

User = get_user_model()


class AppointmentEndpointTests(APITestCase):

    def setUp(self):
        # Create an approved doctor
        self.staff_user = User.objects.create_user(
            username='doctor',
            password='password123',
            role='DOCTOR',
            is_approved=True
        )

        # Create a patient assigned to the doctor
        self.patient = User.objects.create_user(
            username='patient',
            password='password123',
            role='PATIENT',
            assigned_staff=self.staff_user
        )

        self.url = reverse('appointment-list')

    def test_patient_can_request_appointment(self):
        self.client.force_authenticate(user=self.patient)

        response = self.client.post(
            self.url,
            {'reason': 'Routine Prenatal Checkup'},
            format='json'
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            response.data
        )

        appointment = Appointment.objects.get()

        self.assertEqual(appointment.patient, self.patient)
        self.assertEqual(appointment.status, 'REQUESTED')

    def test_approved_doctor_can_schedule_appointment(self):
        self.client.force_authenticate(user=self.staff_user)

        response = self.client.post(
            self.url,
            {
                'patient': str(self.patient.id),
                'date': '2026-12-15',
                'time': '10:30:00',
                'reason': 'Routine prenatal checkup',
            },
            format='json'
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
            response.data
        )

        appointment = Appointment.objects.get()

        self.assertEqual(appointment.patient, self.patient)
        self.assertEqual(appointment.status, 'SCHEDULED')
        self.assertEqual(appointment.doctor, self.staff_user)
