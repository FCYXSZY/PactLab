// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

/// Closed laboratory points. No transfers of native currency or tokens.
/// Agents supply signed observations. The chain does not determine external facts.
contract Trade {
    address[4] public actors; // buyer, seller, reviewer, evidence service
    uint public available = 10000;
    uint public escrow;
    uint public released;
    uint public fees;
    struct Deal { uint8 status; uint8 rule; uint unit; uint cap; bool verified; bytes32 proof; }
    mapping(bytes32 => Deal) public deals;
    mapping(bytes32 => bool) public executed;
    event Change(bytes32 indexed id, bytes32 indexed op, uint kind, bytes32 proof, uint8 status, uint amount);

    constructor(address[4] memory agents) {
        for (uint i; i<4; i++){
            require(agents[i]!=address(0));
            for(uint j; j<i;j++) require(agents[i]!=agents[j]);
        }
        actors=agents;
    }
    // status: 0 absent, 1 escrow, 2 disputed, 3 paused, 4 paid, 5 partial refund, 6 full refund
    function applyStep(bytes32 id,bytes32 op,uint8 kind,bytes32 proof,uint amount,uint cap,uint8 rule) external {
        require(!executed[op] && proof!=0 && id!=0,"invalid/replayed");
        executed[op]=true;
        Deal storage d=deals[id];
        uint8 s=d.status;
        uint role;
        if(kind==1 || kind==2 || kind==5) role=1;
        else if(kind==8 || kind==9) role=2;
        else if(kind==3 || kind==10) role=3;
        require(msg.sender==actors[role],"role");
        if(kind==0){
            require(s==0 && (rule==1 || rule==2) && amount>0 && amount%3==0 && amount<=available,"open");
            available-=amount; escrow+=amount;
            d.unit=amount/3; d.status=1; d.rule=rule; d.cap=cap;
        } else {
            require(s!=0 && rule==d.rule,"version");
            uint u=d.unit;
            if(kind==1 || kind==2){ // certified delivery
                require(s==1,"not held");
                uint pay=kind==1?3*u:2*u;
                escrow-=pay; released+=pay; d.status=kind==1?4:2;
            } else if(kind==3){ // attested evidence, once per order
                require(s==2 && !d.verified && amount<=d.cap && amount<=available,"fee");
                available-=amount; fees+=amount; d.verified=true;
            } else if(kind==4 || kind==10){
                require(s==2 || s>=4,"pause/recheck");
                if(s==2) d.status=3;
            } else if(kind==5 || kind==6 || kind==8 || kind==9){
                require(s==(kind>=8?3:2),"not resolvable");
                escrow-=u;
                if(kind==6 || kind==9){available+=u; d.status=5;}
                else {released+=u; d.status=4;}
            } else if(kind==7){
                require(s==1,"timeout"); available+=3*u; escrow-=3*u; d.status=6;
            } else {
                require(kind==11 || kind==12,"unknown"); // signed handoff / more evidence
            }
        }
        d.proof=proof;
        assert(available+escrow+released+fees==10000);
        emit Change(id,op,kind,proof,d.status,amount);
    }
}
