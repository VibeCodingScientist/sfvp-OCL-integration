// SPDX-License-Identifier: UNLICENSED
pragma solidity 0.8.33;

import {AuthorityVersion, ContractSignature, ExecutorAuthority} from "../contracts/ExecutorAuthority.sol";

interface Vm {
    function addr(uint256 key) external returns (address);
    function sign(uint256 key, bytes32 digest) external returns (uint8 v, bytes32 r, bytes32 s);
    function deal(address account, uint256 amount) external;
    function prank(address caller) external;
    function expectRevert() external;
    function expectRevert(bytes4 selector) external;
    function envString(string calldata name) external returns (string memory);
    function envBytes32(string calldata name) external view returns (bytes32);
    function readFile(string calldata path) external view returns (string memory);
    function parseJsonUint(string calldata json, string calldata key) external pure returns (uint256);
    function parseJsonAddress(string calldata json, string calldata key) external pure returns (address);
    function parseJsonBytes32(string calldata json, string calldata key) external pure returns (bytes32);
    function serializeUint(string calldata obj, string calldata key, uint256 value) external returns (string memory);
    function serializeAddress(string calldata obj, string calldata key, address value) external returns (string memory);
    function serializeBytes32(string calldata obj, string calldata key, bytes32 value) external returns (string memory);
    function writeJson(string calldata json, string calldata path) external;
}

/// @dev Synthetic ledger for the integration experiment.
contract FixtureLedger {
    error ExecutorApprovalRequired();
    error NoReserve();
    error DuplicateAgreement();
    error AlreadySettled();

    ExecutorAuthority public immutable approvals;
    address public immutable sponsor;
    uint256 public immutable fee;
    uint256 public obligations;
    uint256 public reserves;
    uint256 public settlements;
    mapping(bytes32 => uint8) public status;

    constructor(ExecutorAuthority guard, uint256 amount) {
        approvals = guard;
        sponsor = msg.sender;
        fee = amount;
    }

    receive() external payable {}

    function accept(bytes32 agreement, uint64 version, bytes calldata signature) external {
        require(msg.sender == sponsor);
        if (status[agreement] != 0) revert DuplicateAgreement();
        if (!approvals.accepts(address(this), agreement, version, signature)) revert ExecutorApprovalRequired();
        if (address(this).balance < reserves + fee) revert NoReserve();
        status[agreement] = 1;
        ++obligations;
        reserves += fee;
    }

    function settle(bytes32 agreement) external {
        require(msg.sender == sponsor);
        if (status[agreement] != 1) revert AlreadySettled();
        status[agreement] = 2;
        reserves -= fee;
        ++settlements;
        (bool sent,) = address(approvals.executor()).call{value: fee}("");
        require(sent);
    }
}

abstract contract HandoffSuite {
    Vm internal constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    uint256 internal constant KEY_A = 111;
    uint256 internal constant KEY_B = 222;
    uint256 internal constant FEE = 100;
    bytes32 internal constant SOURCE_TERMS = keccak256("synthetic settled research agreement");
    bytes32 internal constant FOLLOW_UP = keccak256("synthetic successor agreement");

    address internal ownerA;
    address internal ownerB;
    ContractSignature internal account;
    AuthorityVersion internal provider;
    ExecutorAuthority internal approvals;
    FixtureLedger internal ledger;

    function createAccount() internal virtual;
    function transferAuthority(address from, address to) internal virtual;
    function accountDigest(bytes32 digest) internal view virtual returns (bytes32);

    function setUp() public {
        ownerA = vm.addr(KEY_A);
        ownerB = vm.addr(KEY_B);
        createAccount();
        approvals = new ExecutorAuthority(account, provider);
        ledger = new FixtureLedger(approvals, FEE);
        vm.deal(address(ledger), FEE);
    }

    function approval(uint256 key, bytes32 agreement, uint64 version) internal returns (bytes memory) {
        bytes32 digest = accountDigest(approvals.digest(address(ledger), agreement, version));
        (uint8 v, bytes32 r, bytes32 s) = vm.sign(key, digest);
        return abi.encodePacked(r, s, v);
    }

    function testSourceExport() public {
        uint64 version = provider.version();
        uint256 beforePayment = address(account).balance;
        ledger.accept(SOURCE_TERMS, version, approval(KEY_A, SOURCE_TERMS, version));
        ledger.settle(SOURCE_TERMS);
        require(address(account).balance - beforePayment == FEE && ledger.settlements() == 1);
        string memory obj = "sourceExport";
        vm.serializeAddress(obj, "executor", address(account));
        vm.serializeUint(obj, "authorityVersionAtAcceptance", version);
        vm.serializeBytes32(obj, "terms", SOURCE_TERMS);
        vm.serializeUint(obj, "paidUnits", FEE);
        vm.writeJson(vm.serializeUint(obj, "settlements", ledger.settlements()), vm.envString("SOURCE_EXPORT"));
    }

    function testDestinationAfterSourceStops() public {
        string memory source = vm.readFile(vm.envString("SOURCE_EXPORT"));
        bytes32 checkpoint = sha256(bytes(source));
        require(checkpoint == vm.envBytes32("SOURCE_CHECKPOINT"));
        require(vm.parseJsonBytes32(source, ".terms") == SOURCE_TERMS);
        require(vm.parseJsonAddress(source, ".executor") == address(account));
        require(vm.parseJsonUint(source, ".settlements") == 1 && vm.parseJsonUint(source, ".paidUnits") == FEE);

        uint64 firstVersion = provider.version();
        require(vm.parseJsonUint(source, ".authorityVersionAtAcceptance") == firstVersion);
        bytes32 agreement = keccak256(abi.encode(FOLLOW_UP, checkpoint));
        bytes memory priorApproval = approval(KEY_A, agreement, firstVersion);

        transferAuthority(ownerA, ownerB);
        uint64 secondVersion = provider.version();
        require(secondVersion == firstVersion + 1);
        vm.expectRevert(FixtureLedger.ExecutorApprovalRequired.selector);
        ledger.accept(agreement, firstVersion, priorApproval);
        require(ledger.obligations() == 0 && ledger.reserves() == 0);

        transferAuthority(ownerB, ownerA);
        uint64 thirdVersion = provider.version();
        require(thirdVersion == secondVersion + 1);
        vm.expectRevert(FixtureLedger.ExecutorApprovalRequired.selector);
        ledger.accept(agreement, firstVersion, priorApproval);
        require(ledger.obligations() == 0 && ledger.reserves() == 0);

        transferAuthority(ownerA, ownerB);
        uint64 currentVersion = provider.version();
        vm.expectRevert(FixtureLedger.ExecutorApprovalRequired.selector);
        ledger.accept(agreement, currentVersion, "");
        require(ledger.obligations() == 0 && ledger.reserves() == 0);
        uint256 beforePayment = address(account).balance;
        ledger.accept(agreement, currentVersion, approval(KEY_B, agreement, currentVersion));
        require(ledger.obligations() == 1 && ledger.reserves() == FEE);
        ledger.settle(agreement);
        vm.expectRevert(FixtureLedger.AlreadySettled.selector);
        ledger.settle(agreement);
        require(address(account).balance - beforePayment == FEE);
        require(ledger.settlements() == 1 && ledger.reserves() == 0);
        require(sha256(bytes(vm.readFile(vm.envString("SOURCE_EXPORT")))) == checkpoint);

        string memory obj = "destination";
        vm.serializeBytes32(obj, "sourceCheckpoint", checkpoint);
        vm.serializeAddress(obj, "executor", address(account));
        vm.serializeUint(obj, "paidUnits", FEE);
        vm.serializeUint(obj, "settlements", ledger.settlements());
        vm.serializeUint(obj, "authorityVersion", currentVersion);
        vm.writeJson(vm.serializeUint(obj, "reserves", ledger.reserves()), vm.envString("DESTINATION_RECEIPT"));
    }
}
