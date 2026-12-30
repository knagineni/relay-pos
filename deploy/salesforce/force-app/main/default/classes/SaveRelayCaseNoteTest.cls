@IsTest
private class SaveRelayCaseNoteTest {
    @TestSetup
    static void grantNotePermissions() {
        PermissionSet noteAccess = [SELECT Id FROM PermissionSet WHERE Name = 'Relay_Support_Note'];
        Id staffId = UserInfo.getUserId();
        if ([SELECT COUNT() FROM PermissionSetAssignment
            WHERE AssigneeId = :staffId AND PermissionSetId = :noteAccess.Id] == 0) {
            insert new PermissionSetAssignment(AssigneeId = staffId, PermissionSetId = noteAccess.Id);
        }
    }

    @IsTest
    static void writesOnlyTheDedicatedField() {
        Case ticket = new Case(Subject = 'Synthetic Relay support', Status = 'New', Origin = 'Phone');
        insert ticket;

        SaveRelayCaseNote.Input input = new SaveRelayCaseNote.Input();
        input.caseId = ticket.Id;
        input.caseNote = 'Relay order S-demo. Status: COMPLETE.';
        List<SaveRelayCaseNote.Result> results = SaveRelayCaseNote.save(
            new List<SaveRelayCaseNote.Input>{input, input}
        );

        Case saved = [SELECT Subject, Relay_Support_Note__c FROM Case WHERE Id = :ticket.Id];
        System.assertEquals(2, results.size());
        System.assertEquals(ticket.Id, results[0].caseId);
        System.assertEquals(ticket.Subject, saved.Subject);
        System.assertEquals(input.caseNote, saved.Relay_Support_Note__c);
    }

    @IsTest
    static void rejectsBlankNote() {
        SaveRelayCaseNote.Input input = new SaveRelayCaseNote.Input();
        input.caseId = (Id) '500000000000001';
        input.caseNote = ' ';
        try {
            SaveRelayCaseNote.save(new List<SaveRelayCaseNote.Input>{input});
            System.assert(false, 'Expected a validation error');
        } catch (SaveRelayCaseNote.InvalidNote expected) {
            System.assert(expected.getMessage().contains('reviewed note'));
        }
    }
}
