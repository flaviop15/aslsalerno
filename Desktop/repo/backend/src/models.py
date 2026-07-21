from datetime import datetime

from pydantic import BaseModel


class Appointment(BaseModel):
    id: int
    bookingCode: str
    patientId: int
    patientLabel: str
    patientAge: int
    patientEmail: str
    patientPhone: str
    patientFiscalCode: str
    recipeNumber: str
    ticketPaid: bool
    exemptionStatus: bool
    exemptionCode: str
    careUnitId: int
    careUnitLabel: str
    structureName: str
    serviceName: str
    specialty: str
    scheduledAt: datetime
    sourceStatus: str
    deliveryOutcome: str
    workflowStatus: str
    providerConfirmed: bool
    needsProviderConfirmation: bool
    communications: int
    activities: int
    no_show: float = 0.0
