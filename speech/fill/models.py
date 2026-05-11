from django.db import models


class UserProfile(models.Model):
    RELATION_CHOICES = [
        ('self',      'Self'),
        ('spouse',    'Spouse'),
        ('parent',    'Parent'),
        ('child',     'Child'),
        ('sibling',   'Sibling'),
        ('friend',    'Friend'),
        ('colleague', 'Colleague'),
        ('other',     'Other'),
    ]

    profile_name = models.CharField(max_length=100, default='My Profile')
    relation     = models.CharField(max_length=20, choices=RELATION_CHOICES, default='self')

    # Personal
    full_name = models.CharField(max_length=200, blank=True)
    date_of_birth = models.CharField(max_length=20, blank=True)
    gender = models.CharField(max_length=50, blank=True)
    blood_group = models.CharField(max_length=10, blank=True)
    nationality = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    emergency_contact = models.CharField(max_length=200, blank=True)
    emergency_phone = models.CharField(max_length=20, blank=True)
    # Qualification
    highest_degree = models.CharField(max_length=100, blank=True)
    specialization = models.CharField(max_length=200, blank=True)
    institution = models.CharField(max_length=200, blank=True)
    year_of_graduation = models.CharField(max_length=10, blank=True)
    percentage_cgpa = models.CharField(max_length=20, blank=True)
    # Medical Registration
    registration_number = models.CharField(max_length=100, blank=True)
    registration_council = models.CharField(max_length=200, blank=True)
    registration_date = models.CharField(max_length=20, blank=True)
    registration_expiry = models.CharField(max_length=20, blank=True)
    # Other
    languages_known = models.CharField(max_length=300, blank=True)
    years_of_experience = models.CharField(max_length=20, blank=True)
    current_designation = models.CharField(max_length=200, blank=True)
    department = models.CharField(max_length=200, blank=True)

    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.full_name or "User Profile"


class FilledForm(models.Model):
    profile = models.ForeignKey(
        UserProfile, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='filled_forms'
    )
    form_title = models.CharField(max_length=200)
    form_data  = models.JSONField()   # [{label, type, value, source}, ...]
    image_data = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.form_title} ({self.created_at.date()})"


class FormSession(models.Model):
    """Active form-filling session — replaces browser sessionStorage."""
    title      = models.CharField(max_length=200)
    fields     = models.JSONField(default=list)  # [{name, label, type, x, y, w, h, value, source}]
    image_data = models.TextField(blank=True)    # base64 data URL of the uploaded form image
    profile_id = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.title} (session {self.pk})"
