
import django_filters

from .models import PregnancyProfile


class PatientProfileFilter(django_filters.FilterSet):
    start_date = django_filters.DateFilter(
        field_name='estimated_due_date',
        lookup_expr='gte'
    )

    end_date = django_filters.DateFilter(
        field_name='estimated_due_date',
        lookup_expr='lte'
    )

    class Meta:
        model = PregnancyProfile
        fields = ['estimated_due_date']
