public with sharing class SaveRelayCaseNote {
    public class Input {
        @InvocableVariable(label='Salesforce Case ID' required=true)
        public Id caseId;

        @InvocableVariable(label='Reviewed Relay support note' required=true)
        public String caseNote;
    }

    public class Result {
        @InvocableVariable(label='Salesforce Case ID')
        public Id caseId;
    }

    public class InvalidNote extends Exception {}

    @InvocableMethod(label='Save Relay Case Note'
        description='Save the reviewed Relay investigation in the dedicated support note field on this case.')
    public static List<Result> save(List<Input> requests) {
        Map<Id, Case> updates = new Map<Id, Case>();
        List<Result> results = new List<Result>();
        for (Input request : requests) {
            if (request.caseId == null || request.caseId.getSObjectType() != Case.SObjectType
                || String.isBlank(request.caseNote) || request.caseNote.length() > 2000) {
                throw new InvalidNote('Select a Salesforce case and supply a reviewed note of up to 2,000 characters.');
            }
            if (updates.containsKey(request.caseId)
                && updates.get(request.caseId).Relay_Support_Note__c != request.caseNote) {
                throw new InvalidNote('Supply one reviewed note per case.');
            }
            updates.put(request.caseId, new Case(
                Id = request.caseId, Relay_Support_Note__c = request.caseNote
            ));
            Result result = new Result();
            result.caseId = request.caseId;
            results.add(result);
        }

        // User-mode DML checks case access and permission to edit the dedicated field.
        List<Case> cases = updates.values();
        update as user cases;
        return results;
    }
}
