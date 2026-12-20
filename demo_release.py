"""Idempotent fictional seed data. No fabricated face embeddings or real identities."""
def seed(store,patient):
    from app import Memory,ActivityDefinition
    from intelligence import Choice,Contact
    samples=[
        ('memory',Memory(subject='Fictional blue mug',description='The fictional blue mug is on the demo shelf.',category='object',aliases=['mug'],approved=True,visible=True,source='Synthetic release fixture').model_dump()),
        ('contact',Contact(name='Fictional caregiver inbox',source='Synthetic release fixture',approved=True,visible=True).model_dump()),
        ('choice',Choice(title='Fictional shirt choice',source='Synthetic release fixture',approved=True,visible=True,category='clothing',options=[dict(label='Blue shirt',reason='An approved demonstration option.'),dict(label='White shirt',reason='An approved alternative.')]).model_dump()),
        ('activity',ActivityDefinition(title='Fictional book routine',source='Synthetic release fixture',approved=True,visible=True,steps=[dict(text='Find your demonstration book.'),dict(text='Place the book on the table.')]).model_dump())]
    for kind,record in samples:
        label=next((record[k] for k in ('subject','name','title') if k in record),None)
        if not any(label in [r.get(k) for k in ('subject','name','title')] for r in store.list(patient,kind)):
            store.save(patient,kind,record)
