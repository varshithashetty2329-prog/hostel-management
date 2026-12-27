from django import forms

from accounts.forms import _apply_bootstrap_classes
from food.models import today_ist


class CsvUploadForm(forms.Form):
    """Form for Warden to upload biometric attendance CSV."""

    csv_file = forms.FileField(
        label='CSV file',
        help_text='Columns: mobile_number, date (YYYY-MM-DD), punch_time (HH:MM).',
        widget=forms.ClearableFileInput(attrs={'accept': '.csv,text/csv'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _apply_bootstrap_classes(self)


class FetchApiForm(forms.Form):
    """Form for Warden to fetch attendance for one date from API (or Demo mode)."""

    date = forms.DateField(
        label='Date',
        widget=forms.DateInput(attrs={'type': 'date'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['date'].initial = today_ist()
        _apply_bootstrap_classes(self)
