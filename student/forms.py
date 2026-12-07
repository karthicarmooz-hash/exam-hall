from django import forms
from .models import Hall,Student
from django.contrib.auth.models import User
from django.contrib.auth.forms import UserCreationForm

class StudentSignupForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ['username', 'email', 'password1', 'password2']
class csvForm(forms.Form):
    csv_file=forms.FileField()
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['csv_file'].widget.attrs.update({'class':'form-control'})

    def save(self):
        print(self.data)

class HallEditForm(forms.ModelForm):
    class Meta:
        model=Hall
        fields=[
            'row',
            'column',
            'hall_number',
            'max_row',
            'max_column',
            'department'
        ]

    def __init__(self, *args, **kwargs):
        super(HallEditForm, self).__init__(*args, **kwargs)
        self.fields['row'].widget.attrs.update({'class': 'form-control'})
        self.fields['column'].widget.attrs.update({'class': 'form-control'})
        self.fields['hall_number'].widget.attrs.update({'class': 'form-control'})
        self.fields['max_row'].widget.attrs.update({'class': 'form-control'})
        self.fields['max_column'].widget.attrs.update({'class': 'form-control'})
        self.fields['department'].widget.attrs.update({'class': 'form-control'})

class StudentForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = [
            'name',
            'reg_number',
            'department',
            'institution',   # ✅ NEW
            'semester',      # ✅ NEW
            'type',          # ✅ NEW
            'subjects',      # ✅ NEW (ManyToMany)
        ]

        widgets = {
            'subjects': forms.CheckboxSelectMultiple(),  # or SelectMultiple
        }

    def __init__(self, *args, **kwargs):
        super(StudentForm, self).__init__(*args, **kwargs)

        self.fields['name'].widget.attrs.update({'class': 'form-control'})
        self.fields['reg_number'].widget.attrs.update({'class': 'form-control'})
        self.fields['department'].widget.attrs.update({'class': 'form-control'})
        self.fields['institution'].widget.attrs.update({'class': 'form-control'})
        self.fields['semester'].widget.attrs.update({'class': 'form-control'})
        self.fields['type'].widget.attrs.update({'class': 'form-control'})