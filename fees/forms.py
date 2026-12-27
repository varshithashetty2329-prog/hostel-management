import calendar
from decimal import Decimal

from django import forms
from django.utils import timezone

from accounts.forms import _apply_bootstrap_classes
from accounts.models import Batch
from rooms.models import Allotment

from .models import MONTH_CHOICES, Fee


def _default_due_date():
    today = timezone.localdate()
    return today.replace(day=min(10, calendar.monthrange(today.year, today.month)[1]))


class BatchFeesForm(forms.Form):
    """Form for Warden to create monthly fees for one student batch."""

    batch = forms.ModelChoiceField(
        queryset=Batch.objects.all(),
        label='Batch',
        empty_label='Choose a batch',
    )
    month = forms.TypedChoiceField(
        choices=MONTH_CHOICES,
        coerce=int,
        label='Month',
    )
    year = forms.IntegerField(
        min_value=2020,
        max_value=2100,
        label='Year',
    )
    due_date = forms.DateField(
        label='Due date',
        help_text='Students who pay after this date will be charged the late fine.',
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    late_fine = forms.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal('0.00'),
        initial=Decimal('0.00'),
        label='Late fine (INR)',
        help_text='Enter 0 if there is no late fine.',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields['batch'].queryset = Batch.objects.all()
        self.fields['month'].initial = today.month
        self.fields['year'].initial = today.year
        self.fields['due_date'].initial = _default_due_date()
        _apply_bootstrap_classes(self)


class GenerateMonthlyFeesForm(forms.Form):
    """Form for Warden to create monthly fee bills for all students who have a room."""

    month = forms.TypedChoiceField(
        choices=MONTH_CHOICES,
        coerce=int,
        label='Month',
    )
    year = forms.IntegerField(
        min_value=2020,
        max_value=2100,
        label='Year',
    )
    due_date = forms.DateField(
        label='Due date',
        help_text='Students who pay after this date will be charged the late fine.',
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    late_fine = forms.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal('0.00'),
        initial=Decimal('0.00'),
        label='Late fine (INR)',
        help_text='Enter 0 if there is no late fine.',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields['month'].initial = today.month
        self.fields['year'].initial = today.year
        self.fields['due_date'].initial = _default_due_date()
        _apply_bootstrap_classes(self)


class AllotmentStudentChoiceField(forms.ModelChoiceField):
    """Displays student name, username, room number, and monthly rent."""

    def label_from_instance(self, obj):
        return (
            f'{obj.resident.label_with_username} - '
            f'Room {obj.room.room_number} (₹{obj.room.monthly_rent})'
        )


class SingleFeeForm(forms.Form):
    """Form for Warden to create a single monthly fee for one student with a room."""

    allotment = AllotmentStudentChoiceField(
        queryset=Allotment.objects.none(),
        label='Student (with room)',
        empty_label='Choose a student',
        help_text="The room's monthly rent is used automatically.",
    )
    month = forms.TypedChoiceField(
        choices=MONTH_CHOICES,
        coerce=int,
        label='Month',
    )
    year = forms.IntegerField(
        min_value=2020,
        max_value=2100,
        label='Year',
    )
    due_date = forms.DateField(
        label='Due date',
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    late_fine = forms.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal('0.00'),
        initial=Decimal('0.00'),
        label='Late fine (INR)',
        help_text='Added only if paid after the due date.',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields['month'].initial = today.month
        self.fields['year'].initial = today.year
        self.fields['due_date'].initial = _default_due_date()
        self.fields['allotment'].queryset = (
            Allotment.objects.filter(
                is_active=True,
                resident__is_active=True,
                resident__role='RESIDENT',
                resident__approval_status='APPROVED',
            )
            .select_related('resident', 'room')
            .order_by('resident__first_name', 'resident__username')
        )
        _apply_bootstrap_classes(self)

    def clean(self):
        cleaned_data = super().clean()
        allotment = cleaned_data.get('allotment')
        month = cleaned_data.get('month')
        year = cleaned_data.get('year')

        if allotment and month and year:
            already_billed = Fee.objects.filter(
                resident=allotment.resident,
                month=month,
                year=year,
            ).exists()
            if already_billed:
                month_name = calendar.month_name[month]
                raise forms.ValidationError(
                    f'{allotment.resident.display_name} already has a fee '
                    f'for {month_name} {year}. The same month cannot be billed twice.'
                )
        return cleaned_data


class FeePaymentSubmitForm(forms.Form):
    """
    Simulated student payment submission form.
    Only asks for UPI / Bank Transfer and a made-up reference number.
    Never asks for card numbers, PINs, OTPs, or real bank details.
    """

    payment_method = forms.ChoiceField(
        choices=Fee.PaymentMethod.choices,
        label='Payment method',
        widget=forms.RadioSelect,
        initial=Fee.PaymentMethod.UPI,
    )
    payment_reference = forms.CharField(
        max_length=60,
        required=True,
        label='Reference number',
        help_text='Enter a made-up reference number (example: DEMO-UPI-1001). Do not use real bank details.',
        widget=forms.TextInput(
            attrs={'placeholder': 'e.g. DEMO-UPI-1001', 'autofocus': True}
        ),
    )

    def __init__(self, *args, fee_id=None, **kwargs):
        self.fee_id = fee_id
        super().__init__(*args, **kwargs)
        self.fields['payment_reference'].widget.attrs['class'] = 'form-control'

    def clean_payment_reference(self):
        ref = (self.cleaned_data.get('payment_reference') or '').strip()
        if not ref:
            raise forms.ValidationError('Please enter a reference number.')

        qs = Fee.objects.filter(payment_reference__iexact=ref)
        if self.fee_id:
            qs = qs.exclude(pk=self.fee_id)
        if qs.exists():
            raise forms.ValidationError(
                'This reference number has already been used. '
                'Please enter a different reference number.'
            )
        return ref
