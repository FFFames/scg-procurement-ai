/**
 * Review Workflow State Machine
 *
 * States: pending -> under_review -> approved/rejected
 *
 * Transitions:
 * - pending -> under_review: When user opens a document for review
 * - under_review -> approved: When user approves all line items and document
 * - under_review -> rejected: When user rejects the entire document
 * - under_review -> pending: When user closes document without action (optional)
 */

export type ReviewState = 'pending' | 'under_review' | 'approved' | 'rejected';

export interface StateTransition {
  from: ReviewState;
  to: ReviewState;
  action: ReviewAction;
  description: string;
}

export type ReviewAction =
  | 'open_for_review'
  | 'approve_document'
  | 'reject_document'
  | 'revert_to_pending'
  | 'reopen_for_review';

interface StateMachineConfig {
  [key: string]: {
    allowedTransitions: ReviewState[];
    description: string;
  };
}

const stateMachine: StateMachineConfig = {
  pending: {
    allowedTransitions: ['under_review'],
    description: 'Document waiting for review',
  },
  under_review: {
    allowedTransitions: ['approved', 'rejected', 'pending'],
    description: 'Document currently being reviewed',
  },
  approved: {
    allowedTransitions: ['under_review'],
    description: 'Document approved and ready for processing',
  },
  rejected: {
    allowedTransitions: ['under_review', 'pending'],
    description: 'Document rejected and needs correction',
  },
};

/**
 * Check if a transition is allowed
 */
export function canTransition(from: ReviewState, to: ReviewState): boolean {
  const fromState = stateMachine[from];
  if (!fromState) {
    throw new Error(`Invalid state: ${from}`);
  }

  return fromState.allowedTransitions.includes(to);
}

/**
 * Get the next state based on action
 */
export function getNextState(currentState: ReviewState, action: ReviewAction): ReviewState {
  const transitions: Record<ReviewAction, Record<ReviewState, ReviewState>> = {
    open_for_review: {
      pending: 'under_review',
      approved: 'under_review',
      rejected: 'under_review',
      under_review: 'under_review',
    },
    approve_document: {
      under_review: 'approved',
    },
    reject_document: {
      under_review: 'rejected',
    },
    revert_to_pending: {
      under_review: 'pending',
      approved: 'pending',
      rejected: 'pending',
    },
    reopen_for_review: {
      approved: 'under_review',
      rejected: 'under_review',
      pending: 'under_review',
    },
  };

  const nextStates = transitions[action];
  if (!nextStates || nextStates[currentState] === undefined) {
    throw new Error(
      `Invalid transition from ${currentState} with action ${action}`
    );
  }

  return nextStates[currentState];
}

/**
 * Get state description
 */
export function getStateDescription(state: ReviewState): string {
  const stateConfig = stateMachine[state];
  return stateConfig?.description || 'Unknown state';
}

/**
 * Get all allowed transitions from a state
 */
export function getAllowedTransitions(state: ReviewState): ReviewState[] {
  const stateConfig = stateMachine[state];
  if (!stateConfig) {
    throw new Error(`Invalid state: ${state}`);
  }
  return stateConfig.allowedTransitions;
}

/**
 * Validate a state transition with error details
 */
export function validateTransition(
  from: ReviewState,
  to: ReviewState
): { valid: boolean; error?: string } {
  try {
    const valid = canTransition(from, to);
    return {
      valid,
      error: valid ? undefined : `Cannot transition from ${from} to ${to}`,
    };
  } catch (error) {
    return {
      valid: false,
      error: error instanceof Error ? error.message : 'Invalid transition',
    };
  }
}

/**
 * Get available actions for a state
 */
export function getAvailableActions(state: ReviewState): ReviewAction[] {
  const availableTransitions = getAllowedTransitions(state);

  const actionMap: Record<ReviewState, ReviewAction[]> = {
    pending: ['open_for_review'],
    under_review: ['approve_document', 'reject_document', 'revert_to_pending'],
    approved: ['reopen_for_review'],
    rejected: ['reopen_for_review', 'revert_to_pending'],
  };

  return actionMap[state] || [];
}